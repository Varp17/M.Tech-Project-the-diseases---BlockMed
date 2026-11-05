"""
Autonomous Continuous Training & Monitoring Daemon (24/7 Background Pipeline)
Periodically executes federated learning rounds, monitors backpropagation gradients,
discovers unsupervised disease phenotypes, and updates project logs.
"""

import time
import threading
import logging
from typing import Dict, Any, Callable, Optional

logger = logging.getLogger("ContinuousTrainer")

class ContinuousTrainingDaemon:
    """
    Manages continuous 24/7 learning, periodic gradient updates,
    model quality auditing, and automated status logging.
    """
    def __init__(self, step_callback: Callable[[bool], Dict[str, Any]], interval_seconds: int = 1800):
        self.step_callback = step_callback
        self.interval_seconds = interval_seconds  # Default 30 minutes (1800s)
        self.is_running = False
        self.thread: Optional[threading.Thread] = None
        self.cycle_count = 0
        self.last_run_timestamp = None
        self.last_result = None
        self.error_count = 0

    def _loop(self):
        logger.info(f"[ContinuousTrainer] 24/7 Learning Daemon started. Interval: {self.interval_seconds}s")
        while self.is_running:
            try:
                self.cycle_count += 1
                self.last_run_timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
                logger.info(f"[ContinuousTrainer] Executing Cycle #{self.cycle_count} at {self.last_run_timestamp}")

                # Execute honest federated backpropagation step
                result = self.step_callback(False)
                self.last_result = result
                logger.info(f"[ContinuousTrainer] Cycle #{self.cycle_count} completed. Accuracy: {result.get('current_accuracy')}%")

            except Exception as e:
                self.error_count += 1
                logger.error(f"[ContinuousTrainer] Error in cycle #{self.cycle_count}: {e}")

            # Sleep in 1-second slices so thread can terminate cleanly on stop()
            for _ in range(self.interval_seconds):
                if not self.is_running:
                    break
                time.sleep(1)

        logger.info("[ContinuousTrainer] 24/7 Learning Daemon stopped cleanly.")

    def start(self, interval_seconds: Optional[int] = None):
        if self.is_running:
            return {"status": "ALREADY_RUNNING", "cycles_completed": self.cycle_count}
        if interval_seconds:
            self.interval_seconds = interval_seconds

        self.is_running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        return {
            "status": "STARTED",
            "interval_seconds": self.interval_seconds,
            "interval_minutes": round(self.interval_seconds / 60, 1)
        }

    def stop(self):
        if not self.is_running:
            return {"status": "NOT_RUNNING"}
        self.is_running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        return {
            "status": "STOPPED",
            "total_cycles_completed": self.cycle_count
        }

    def get_status(self) -> Dict[str, Any]:
        return {
            "daemon_active": self.is_running,
            "interval_seconds": self.interval_seconds,
            "interval_minutes": round(self.interval_seconds / 60, 1),
            "total_cycles_completed": self.cycle_count,
            "last_run_timestamp": self.last_run_timestamp,
            "error_count": self.error_count,
            "latest_cycle_result": self.last_result
        }
