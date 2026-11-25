"""The worker must finish stopping before a replacement can be launched."""
import threading
from src.continuous_trainer import ContinuousTrainingDaemon


def test_stop_during_training_prevents_overlapping_restart():
    entered, release = threading.Event(), threading.Event()
    calls = []
    def step(attack):
        calls.append(threading.get_ident())
        entered.set()
        release.wait(2)
        return {'current_accuracy': 80}
    daemon = ContinuousTrainingDaemon(step, interval_seconds=5)
    try:
        assert daemon.start()['status'] == 'STARTED'
        assert entered.wait(1)
        original = daemon.thread
        assert daemon.stop(timeout=0)['status'] == 'STOPPING'
        assert daemon.start()['status'] == 'STOPPING'
        assert daemon.thread is original
        assert len(calls) == 1
        release.set()
        original.join(timeout=1)
        assert not original.is_alive()
        assert daemon.get_status()['total_cycles_completed'] == 1
        assert daemon.start()['status'] == 'STARTED'
    finally:
        release.set()
        daemon.stop(timeout=1)
