"""Unit tests for EventSpine SQLite WAL broker and DLQ."""

from __future__ import annotations

from pathlib import Path

import pytest

from pulse_spine import EventSpine


def test_publish_consume_ack_cycle(tmp_path: Path) -> None:
    spine = EventSpine(tmp_path / "spine.db")
    fake_sk = "".join(("sk", "-", "1234567890123456789012"))
    rec = spine.publish("jobs", {"task": "build", "api_key": fake_sk})
    assert rec.payload["api_key"] == "[REDACTED]"
    assert spine.stats() == {"pending": 1, "inflight": 0, "dlq": 0}

    batch = spine.consume("jobs", limit=5)
    assert len(batch) == 1
    assert batch[0].id == rec.id
    assert batch[0].attempts == 1
    assert spine.stats() == {"pending": 0, "inflight": 1, "dlq": 0}

    assert spine.ack(rec.id) is True
    assert spine.ack(rec.id) is False
    assert spine.stats() == {"pending": 0, "inflight": 0, "dlq": 0}


def test_nack_to_dlq_and_replay(tmp_path: Path) -> None:
    spine = EventSpine(tmp_path / "spine.db")
    rec = spine.publish("mail", {"email": "alice@example.com"}, max_retries=2)
    assert rec.payload["email"] == "[REDACTED_EMAIL]"

    b1 = spine.consume("mail")
    fake_bearer = " ".join(("Bearer", "secret-token-1234567890"))
    assert spine.nack(b1[0].id, error=fake_bearer) == "pending"

    b2 = spine.consume("mail")
    assert spine.nack(b2[0].id, error="permanent failure") == "dlq"

    dlq_items = spine.list_dlq(topic="mail")
    assert len(dlq_items) == 1
    assert dlq_items[0].id == rec.id
    assert dlq_items[0].attempts == 2

    assert spine.replay_dlq(rec.id) is True
    assert spine.list_dlq() == []
    assert spine.stats()["pending"] == 1


def test_publish_validation(tmp_path: Path) -> None:
    spine = EventSpine(tmp_path / "spine.db")
    with pytest.raises(ValueError, match="topic"):
        spine.publish("   ", {"ok": True})
    with pytest.raises(ValueError, match="max_retries"):
        spine.publish("jobs", {"ok": True}, max_retries=0)
