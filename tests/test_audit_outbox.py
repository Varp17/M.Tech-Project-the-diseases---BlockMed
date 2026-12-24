"""Unit tests for the Phase 2 one-time audit outbox."""

import pytest

from src.audit_outbox import AuditOutbox, compute_audit_hash


def test_record_once_persists_and_blocks_duplicate(tmp_path):
    outbox = AuditOutbox(tmp_path / "audit.sqlite3")
    first = outbox.record_once(
        event_id="req-001-approved",
        event_type="approval",
        hospital_id="site-a",
        actor_role="admin",
        metadata={"record_id": "req-001", "decision": "approved"},
        tx_hash="0xabc123",
    )
    assert len(first["payload_hash"]) == 64
    assert first["tx_hash"] == "0xabc123"

    with pytest.raises(ValueError, match="already recorded"):
        outbox.record_once(
            event_id="req-001-approved",
            event_type="approval",
            hospital_id="site-a",
            actor_role="admin",
            metadata={"record_id": "req-001", "decision": "approved"},
        )

    events = outbox.list_events(hospital_id="site-a")
    assert len(events) == 1
    assert events[0]["event_id"] == "req-001-approved"


def test_compute_audit_hash_rejects_raw_patient_data():
    with pytest.raises(ValueError, match="forbidden fields"):
        compute_audit_hash("evt-1", "submission", {"patient_name": "Jane Doe"})

    with pytest.raises(ValueError, match="forbidden fields"):
        compute_audit_hash("evt-2", "submission", {"image_bytes": "base64..."})
