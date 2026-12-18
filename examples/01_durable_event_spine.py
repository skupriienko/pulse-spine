"""Example 1: Durable SQLite WAL EventSpine with retry and DLQ replay."""

from __future__ import annotations

import tempfile
from pathlib import Path

from pulse_spine import EventSpine, trace_scope


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        spine = EventSpine(Path(tmp) / "spine.db")
        with trace_scope() as ctx:
            evt = spine.publish(
                "emails",
                {"to": "alice@example.com", "template": "welcome"},
                max_retries=2,
            )
            print("Published:", evt.id, "trace_id:", ctx.trace_id)

        batch1 = spine.consume("emails", limit=1)
        state1 = spine.nack(batch1[0].id, error="SMTP timeout")
        print("After 1st nack:", state1)

        batch2 = spine.consume("emails", limit=1)
        state2 = spine.nack(batch2[0].id, error="SMTP timeout")
        print("After 2nd nack:", state2, "DLQ count:", len(spine.list_dlq()))

        spine.replay_dlq(evt.id)
        batch3 = spine.consume("emails", limit=1)
        spine.ack(batch3[0].id)
        print("Replayed & acked:", spine.stats())


if __name__ == "__main__":
    main()
