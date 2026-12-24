import json
import subprocess
from types import SimpleNamespace

from src.local_mirror import mirror_checkpoint


def test_mirror_reports_timeout_without_claiming_consensus(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("node", 35)
    monkeypatch.setattr(subprocess, "run", timeout)
    assert mirror_checkpoint("a" * 64, [1000] * 4)["status"] == "Unconfirmed"


def test_mirror_checks_identity_and_preserves_decision(monkeypatch):
    receipt = {"status": "RolledBack", "state_hash": "b" * 64}
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs:
                        SimpleNamespace(stdout=json.dumps(receipt)))
    assert mirror_checkpoint("a" * 64, [1000] * 4)["status"] == "Unconfirmed"
    assert mirror_checkpoint("b" * 64, [1000] * 4) == receipt
