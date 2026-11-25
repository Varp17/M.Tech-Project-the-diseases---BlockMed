"""Durable local model checkpoints with atomic writes and verified lineage."""
from copy import deepcopy
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
import time
import numpy as np

logger = logging.getLogger(__name__)


def atomic_json_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, allow_nan=False, sort_keys=True, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class CheckpointRecord:
    def __init__(self, round_num, state_dict, parent_hash, metadata=None):
        if round_num < 0:
            raise ValueError('Checkpoint round must be non-negative')
        self.round_num = round_num
        self.timestamp = time.time()
        self.parent_hash = parent_hash
        self.metadata = deepcopy(metadata or {})
        self.state_dict = {}
        for key, value in state_dict.items():
            if hasattr(value, 'detach'):
                value = value.detach().cpu().numpy()
            array = np.array(value, copy=True)
            if not np.issubdtype(array.dtype, np.number) or not np.isfinite(array).all():
                raise ValueError('Checkpoint parameters must be finite numeric arrays')
            array.flags.writeable = False
            self.state_dict[key] = array
        self.state_hash = self._compute_state_hash()
        self.status = 'CANDIDATE'

    def _compute_state_hash(self):
        hasher = hashlib.sha256()
        hasher.update(json.dumps([self.round_num, self.parent_hash], separators=(',', ':')).encode())
        for key in sorted(self.state_dict):
            array = self.state_dict[key]
            hasher.update(json.dumps([key, array.dtype.str, list(array.shape)], separators=(',', ':')).encode())
            hasher.update(array.tobytes(order='C'))
        return hasher.hexdigest()

    def verify(self):
        return self.state_hash == self._compute_state_hash()

    def to_dict(self):
        return deepcopy({'round_num': self.round_num, 'state_hash': self.state_hash,
                         'parent_hash': self.parent_hash, 'timestamp': self.timestamp,
                         'status': self.status, 'metadata': self.metadata})

    def to_disk(self):
        return {**self.to_dict(), 'format_version': 2, 'parameters': {
            key: {'dtype': value.dtype.str, 'shape': list(value.shape), 'values': value.tolist()}
            for key, value in self.state_dict.items()}}


class CheckpointManager:
    def __init__(self, checkpoint_dir='./checkpoints'):
        self.checkpoint_dir = str(Path(checkpoint_dir).resolve())
        Path(self.checkpoint_dir).mkdir(parents=True, exist_ok=True)
        self.history = {}
        self.round_to_hash = {}
        self.genesis_hash = '0' * 64
        self.latest_verified_hash = self.genesis_hash
        self.recovery_errors = []
        self._lock = threading.RLock()
        self._reload()

    def _path(self, checkpoint):
        return Path(self.checkpoint_dir) / f'checkpoint_r{checkpoint.round_num:06d}_{checkpoint.state_hash}.json'

    def _reload(self):
        records = []
        for path in Path(self.checkpoint_dir).glob('checkpoint_r*.json'):
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
                if payload.get('format_version') != 2:
                    continue  # Legacy metadata-only receipts cannot restore weights.
                weights = {key: np.asarray(value['values'], dtype=value['dtype']).reshape(value['shape'])
                           for key, value in payload['parameters'].items()}
                record = CheckpointRecord(payload['round_num'], weights, payload['parent_hash'], payload['metadata'])
                if record.state_hash != payload['state_hash']:
                    raise ValueError('parameter hash mismatch')
                if payload['status'] not in {'CANDIDATE', 'VERIFIED'}:
                    raise ValueError('unsupported checkpoint status')
                record.timestamp = payload['timestamp']
                record.status = payload['status']
                records.append(record)
            except (ValueError, KeyError, TypeError, OSError) as error:
                self.recovery_errors.append(f'{path.name}: {error}')
        for record in sorted(records, key=lambda cp: (cp.round_num, cp.timestamp)):
            if record.parent_hash != self.genesis_hash and record.parent_hash not in self.history:
                self.recovery_errors.append(f'round {record.round_num}: missing or corrupt parent')
                continue
            self.history[record.state_hash] = record
            self.round_to_hash[record.round_num] = record.state_hash
            if record.status == 'VERIFIED':
                self.latest_verified_hash = record.state_hash
        if self.recovery_errors:
            logger.warning('Checkpoint recovery rejected %s invalid record(s)', len(self.recovery_errors))

    @staticmethod
    def _compute_state_hash(state_dict, round_num=1, parent_hash='0' * 64):
        return CheckpointRecord(round_num, state_dict, parent_hash).state_hash

    def save_checkpoint(self, round_num, state_dict, metadata=None):
        with self._lock:
            latest = self.history.get(self.latest_verified_hash)
            if latest and round_num <= latest.round_num:
                raise ValueError('New checkpoint round must follow the latest verified round')
            record = CheckpointRecord(round_num, state_dict, self.latest_verified_hash, metadata)
            atomic_json_write(self._path(record), record.to_disk())
            self.history[record.state_hash] = record
            self.round_to_hash[round_num] = record.state_hash
            return record

    def certify_checkpoint(self, state_hash):
        with self._lock:
            record = self.history.get(state_hash)
            if record is None:
                return False
            if not record.verify():
                raise ValueError('Cannot certify a corrupted checkpoint')
            if record.state_hash == self.latest_verified_hash:
                return True
            if record.parent_hash != self.latest_verified_hash:
                raise ValueError('Cannot certify a stale checkpoint branch')
            prior_status = record.status
            record.status = 'VERIFIED'
            try:
                atomic_json_write(self._path(record), record.to_disk())
            except Exception:
                record.status = prior_status
                raise
            self.latest_verified_hash = state_hash
            return True

    def rollback_to_latest_verified(self):
        with self._lock:
            record = self.history.get(self.latest_verified_hash)
            if record and not record.verify():
                raise ValueError('Certified checkpoint integrity check failed')
            return record

    def get_lineage(self, state_hash):
        with self._lock:
            lineage = []
            while state_hash in self.history and state_hash not in lineage:
                lineage.append(state_hash)
                state_hash = self.history[state_hash].parent_hash
            return lineage

    def save_runtime_state(self, state):
        with self._lock:
            atomic_json_write(Path(self.checkpoint_dir) / 'runtime.json', {
                'latest_verified_hash': self.latest_verified_hash, 'state': deepcopy(state)})

    def load_runtime_state(self, restore_checkpoint_pointer=False):
        """Load one committed runtime/model pair, ignoring later orphan receipts.

        Certification and runtime commit are separate atomic writes. After a
        crash, a valid runtime pointer is authoritative for the active state.
        Newer verified receipts remain available as nonactive audit records.
        """
        path = Path(self.checkpoint_dir) / 'runtime.json'
        if not path.exists():
            return None
        with self._lock:
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
                committed_hash = payload['latest_verified_hash']
                record = self.history.get(committed_hash)
                if not record or record.status != 'VERIFIED' or not record.verify() or not isinstance(payload['state'], dict):
                    return None
                if restore_checkpoint_pointer:
                    self.latest_verified_hash = committed_hash
                elif committed_hash != self.latest_verified_hash:
                    return None
                return payload['state']
            except (ValueError, KeyError, OSError):
                return None

    @property
    def verified_history(self):
        with self._lock:
            active = set(self.get_lineage(self.latest_verified_hash))
            return [{**cp.to_dict(), 'active_lineage': cp.state_hash in active}
                    for cp in sorted(self.history.values(), key=lambda cp: cp.round_num) if cp.status == 'VERIFIED']
