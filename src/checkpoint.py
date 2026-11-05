"""
Model Checkpoint & DAG State Machine Manager
Implements canonical SHA-256 state serialization, checkpoint lineage tracking,
and automated rollback verification for Federated Learning in Multi-Hospital Oncology.
"""

import os
import json
import hashlib
import time
from typing import Dict, List, Any, Optional

class CheckpointRecord:
    def __init__(self, round_num: int, state_dict: Dict[str, Any], parent_hash: str, metadata: Optional[Dict[str, Any]] = None):
        self.round_num = round_num
        self.timestamp = time.time()
        self.parent_hash = parent_hash
        self.metadata = metadata or {}
        self.state_dict = state_dict
        self.state_hash = self._compute_state_hash()
        self.status = "CANDIDATE"  # CANDIDATE, VERIFIED, QUARANTINED, ROLLED_BACK

    def _compute_state_hash(self) -> str:
        """Computes a deterministic SHA-256 hash across all tensor/parameter arrays."""
        hasher = hashlib.sha256()
        hasher.update(str(self.round_num).encode('utf-8'))
        hasher.update(self.parent_hash.encode('utf-8'))
        
        # Sort keys deterministically
        for key in sorted(self.state_dict.keys()):
            val = self.state_dict[key]
            if hasattr(val, 'tobytes'):  # numpy array
                b_val = val.tobytes()
            elif hasattr(val, 'cpu'):   # torch tensor
                b_val = val.cpu().numpy().tobytes()
            elif isinstance(val, (list, tuple)):
                b_val = str(val).encode('utf-8')
            else:
                b_val = str(val).encode('utf-8')
            hasher.update(key.encode('utf-8'))
            hasher.update(b_val)
        return hasher.hexdigest()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "round_num": self.round_num,
            "state_hash": self.state_hash,
            "parent_hash": self.parent_hash,
            "timestamp": self.timestamp,
            "status": self.status,
            "metadata": self.metadata
        }

class CheckpointManager:
    """
    Maintains the Directed Acyclic Graph (DAG) of model checkpoints.
    Enables backtracking to the last verified uncorrupted state.
    """
    def __init__(self, checkpoint_dir: str = "./checkpoints"):
        self.checkpoint_dir = checkpoint_dir
        os.makedirs(checkpoint_dir, exist_ok=True)
        self.history: Dict[str, CheckpointRecord] = {}
        self.round_to_hash: Dict[int, str] = {}
        self.genesis_hash = "0" * 64
        self.latest_verified_hash = self.genesis_hash

    @staticmethod
    def _compute_state_hash(state_dict: Dict[str, Any], round_num: int = 1, parent_hash: str = "0" * 64) -> str:
        """Utility method to compute deterministic SHA-256 state hash for candidate parameters."""
        rec = CheckpointRecord(round_num, state_dict, parent_hash)
        return rec.state_hash

    def save_checkpoint(self, round_num: int, state_dict: Dict[str, Any], metadata: Optional[Dict[str, Any]] = None) -> CheckpointRecord:
        parent_hash = self.round_to_hash.get(round_num - 1, self.genesis_hash)
        cp = CheckpointRecord(round_num, state_dict, parent_hash, metadata)
        
        self.history[cp.state_hash] = cp
        self.round_to_hash[round_num] = cp.state_hash
        
        # Write metadata receipt to disk
        meta_path = os.path.join(self.checkpoint_dir, f"checkpoint_r{round_num:03d}_{cp.state_hash[:8]}.json")
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(cp.to_dict(), f, indent=2)
            
        return cp

    def certify_checkpoint(self, state_hash: str) -> bool:
        """Marks a candidate checkpoint as VERIFIED by consensus."""
        if state_hash in self.history:
            self.history[state_hash].status = "VERIFIED"
            self.latest_verified_hash = state_hash
            return True
        return False

    def rollback_to_latest_verified(self) -> Optional[CheckpointRecord]:
        """
        Executes autonomous state rollback to the last verified checkpoint in the DAG.
        Returns the clean checkpoint state.
        """
        if self.latest_verified_hash in self.history:
            clean_cp = self.history[self.latest_verified_hash]
            return clean_cp
        return None

    def get_lineage(self, state_hash: str) -> List[str]:
        lineage = []
        curr = state_hash
        while curr in self.history and curr != self.genesis_hash:
            lineage.append(curr)
            curr = self.history[curr].parent_hash
        return lineage

    @property
    def verified_history(self) -> List[Dict[str, Any]]:
        """Returns ordered list of all certified on-chain checkpoints sorted by round number."""
        verified = [cp for cp in self.history.values() if cp.status == "VERIFIED"]
        verified.sort(key=lambda cp: cp.round_num)
        return [cp.to_dict() for cp in verified]

