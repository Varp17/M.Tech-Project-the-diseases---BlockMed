"""Single-worker background trainer with explicit stopping and restart semantics."""
from copy import deepcopy
import logging
import threading
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class ContinuousTrainingDaemon:
    def __init__(self, step_callback, interval_seconds=1800):
        self.step_callback = step_callback
        self.interval_seconds = interval_seconds
        self.thread = None
        self.cycle_count = 0
        self.last_run_timestamp = None
        self.last_result = None
        self.error_count = 0
        self._stop_event = threading.Event()
        self._lock = threading.RLock()

    @property
    def is_running(self):
        return bool(self.thread and self.thread.is_alive() and not self._stop_event.is_set())

    def _loop(self):
        while not self._stop_event.is_set():
            try:
                with self._lock:
                    self.last_run_timestamp = datetime.now(timezone.utc).isoformat()
                result = self.step_callback(False)
                with self._lock:
                    self.last_result = deepcopy(result)
                    self.cycle_count += 1
            except Exception:
                with self._lock:
                    self.error_count += 1
                logger.exception('Continuous training cycle failed')
            if self._stop_event.wait(self.interval_seconds):
                break

    def start(self, interval_seconds=None):
        with self._lock:
            if self.thread and self.thread.is_alive():
                return {'status': 'STOPPING' if self._stop_event.is_set() else 'ALREADY_RUNNING',
                        'cycles_completed': self.cycle_count}
            if interval_seconds is not None:
                if not 5 <= interval_seconds <= 86400:
                    raise ValueError('Training interval must be between 5 and 86400 seconds')
                self.interval_seconds = interval_seconds
            self._stop_event = threading.Event()
            self.thread = threading.Thread(target=self._loop, daemon=True, name='blockmed-trainer')
            self.thread.start()
            return {'status': 'STARTED', 'interval_seconds': self.interval_seconds,
                    'interval_minutes': round(self.interval_seconds / 60, 1)}

    def stop(self, timeout=2.0):
        with self._lock:
            worker = self.thread
            if not worker or not worker.is_alive():
                return {'status': 'NOT_RUNNING', 'total_cycles_completed': self.cycle_count}
            self._stop_event.set()
        worker.join(timeout=timeout)
        return {'status': 'STOPPING' if worker.is_alive() else 'STOPPED',
                'total_cycles_completed': self.cycle_count}

    def get_status(self):
        with self._lock:
            return deepcopy({'daemon_active': self.is_running,
                             'daemon_stopping': bool(self.thread and self.thread.is_alive() and self._stop_event.is_set()),
                             'interval_seconds': self.interval_seconds,
                             'interval_minutes': round(self.interval_seconds / 60, 1),
                             'total_cycles_completed': self.cycle_count,
                             'last_run_timestamp': self.last_run_timestamp,
                             'error_count': self.error_count, 'latest_cycle_result': self.last_result})
