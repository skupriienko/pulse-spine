"""Zero-daemon SQLite WAL durable event broker with Dead-Letter Queue (DLQ)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pulse_spine.redact import redact_value
from pulse_spine.trace import current_trace_id, new_trace_id

_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 3,
    created_at REAL NOT NULL,
    available_at REAL NOT NULL,
    last_error TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_events_topic_status_avail
    ON events (topic, status, available_at);

CREATE TABLE IF NOT EXISTS dlq (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    attempts INTEGER NOT NULL,
    last_error TEXT NOT NULL,
    failed_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dlq_topic_failed
    ON dlq (topic, failed_at);
"""


@dataclass(frozen=True, slots=True)
class EventRecord:
    """Immutable view of a queued event."""

    id: str
    topic: str
    trace_id: str
    payload: dict[str, Any]
    status: str
    attempts: int
    max_retries: int
    created_at: float
    available_at: float
    last_error: str = ""


@dataclass(frozen=True, slots=True)
class DeadLetterRecord:
    """Immutable view of a dead-lettered event."""

    id: str
    topic: str
    trace_id: str
    payload: dict[str, Any]
    attempts: int
    last_error: str
    failed_at: float


class EventSpine:
    """Zero-daemon SQLite WAL durable event broker with retry & DLQ."""

    def __init__(self, db_path: Path | str, *, redact_payload: bool = True) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.redact_payload = redact_payload
        self._init_db()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def publish(
        self,
        topic: str,
        payload: dict[str, Any],
        *,
        trace_id: str | None = None,
        max_retries: int = 3,
        delay_seconds: float = 0.0,
        event_id: str | None = None,
    ) -> EventRecord:
        """Persist a new event to the WAL spine."""
        if not topic or not topic.strip():
            raise ValueError("topic must be a non-empty string")
        if max_retries < 1:
            raise ValueError("max_retries must be >= 1")

        now = time.time()
        eid = event_id or f"evt-{uuid.uuid4().hex[:16]}"
        tid = trace_id or current_trace_id() or new_trace_id()
        clean_payload = redact_value(payload) if self.redact_payload else dict(payload)
        payload_json = json.dumps(clean_payload, sort_keys=True, separators=(",", ":"))
        avail = now + max(0.0, delay_seconds)

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO events (
                    id, topic, trace_id, payload_json, status,
                    attempts, max_retries, created_at, available_at, last_error
                )
                VALUES (?, ?, ?, ?, 'pending', 0, ?, ?, ?, '')
                """,
                (eid, topic, tid, payload_json, max_retries, now, avail),
            )
            conn.execute("COMMIT")

        return EventRecord(
            id=eid,
            topic=topic,
            trace_id=tid,
            payload=clean_payload,
            status="pending",
            attempts=0,
            max_retries=max_retries,
            created_at=now,
            available_at=avail,
            last_error="",
        )

    def consume(self, topic: str, *, limit: int = 10) -> list[EventRecord]:
        """Atomically lease up to `limit` available events for `topic`."""
        if limit < 1:
            return []
        now = time.time()
        records: list[EventRecord] = []
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """
                SELECT id, topic, trace_id, payload_json, status,
                       attempts, max_retries, created_at, available_at, last_error
                FROM events
                WHERE topic = ? AND status = 'pending' AND available_at <= ?
                ORDER BY created_at ASC, rowid ASC
                LIMIT ?
                """,
                (topic, now, limit),
            ).fetchall()
            for row in rows:
                new_attempts = int(row["attempts"]) + 1
                conn.execute(
                    "UPDATE events SET status = 'inflight', attempts = ? WHERE id = ?",
                    (new_attempts, row["id"]),
                )
                records.append(
                    EventRecord(
                        id=str(row["id"]),
                        topic=str(row["topic"]),
                        trace_id=str(row["trace_id"]),
                        payload=json.loads(str(row["payload_json"])),
                        status="inflight",
                        attempts=new_attempts,
                        max_retries=int(row["max_retries"]),
                        created_at=float(row["created_at"]),
                        available_at=float(row["available_at"]),
                        last_error=str(row["last_error"]),
                    )
                )
            conn.execute("COMMIT")
        return records

    def ack(self, event_id: str) -> bool:
        """Acknowledge and remove a processed event."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            conn.execute("COMMIT")
            return bool(cur.rowcount > 0)

    def nack(self, event_id: str, error: str = "", *, backoff_seconds: float = 0.0) -> str:
        """Return an event to pending or move it to the DLQ if max_retries is reached.

        Returns the resulting state: `'pending'`, `'dlq'`, or `'missing'`.
        """
        now = time.time()
        safe_err = redact_value(error) if self.redact_payload else error
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id, topic, trace_id, payload_json, attempts, max_retries "
                "FROM events WHERE id = ?",
                (event_id,),
            ).fetchone()
            if row is None:
                conn.execute("COMMIT")
                return "missing"

            attempts = int(row["attempts"])
            max_retries = int(row["max_retries"])
            if attempts >= max_retries:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO dlq (
                        id, topic, trace_id, payload_json, attempts, last_error, failed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["id"],
                        row["topic"],
                        row["trace_id"],
                        row["payload_json"],
                        attempts,
                        str(safe_err),
                        now,
                    ),
                )
                conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
                conn.execute("COMMIT")
                return "dlq"

            conn.execute(
                "UPDATE events SET status = 'pending', available_at = ?, last_error = ? "
                "WHERE id = ?",
                (now + max(0.0, backoff_seconds), str(safe_err), event_id),
            )
            conn.execute("COMMIT")
            return "pending"

    def list_dlq(self, *, topic: str | None = None, limit: int = 50) -> list[DeadLetterRecord]:
        """List dead-lettered events."""
        with self._connect() as conn:
            if topic:
                rows = conn.execute(
                    "SELECT * FROM dlq WHERE topic = ? ORDER BY failed_at DESC LIMIT ?",
                    (topic, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM dlq ORDER BY failed_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            DeadLetterRecord(
                id=str(r["id"]),
                topic=str(r["topic"]),
                trace_id=str(r["trace_id"]),
                payload=json.loads(str(r["payload_json"])),
                attempts=int(r["attempts"]),
                last_error=str(r["last_error"]),
                failed_at=float(r["failed_at"]),
            )
            for r in rows
        ]

    def replay_dlq(self, event_id: str, *, max_retries: int = 3) -> bool:
        """Move a dead-lettered event back into the pending queue."""
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM dlq WHERE id = ?", (event_id,)).fetchone()
            if row is None:
                conn.execute("COMMIT")
                return False
            conn.execute(
                """
                INSERT OR REPLACE INTO events (
                    id, topic, trace_id, payload_json, status,
                    attempts, max_retries, created_at, available_at, last_error
                )
                VALUES (?, ?, ?, ?, 'pending', 0, ?, ?, ?, '')
                """,
                (
                    row["id"],
                    row["topic"],
                    row["trace_id"],
                    row["payload_json"],
                    max_retries,
                    now,
                    now,
                ),
            )
            conn.execute("DELETE FROM dlq WHERE id = ?", (event_id,))
            conn.execute("COMMIT")
            return True

    def stats(self) -> dict[str, int]:
        """Return counts of pending, inflight, and dead-lettered events."""
        with self._connect() as conn:
            pending = int(
                conn.execute("SELECT COUNT(*) FROM events WHERE status = 'pending'").fetchone()[0]
            )
            inflight = int(
                conn.execute("SELECT COUNT(*) FROM events WHERE status = 'inflight'").fetchone()[0]
            )
            dlq = int(conn.execute("SELECT COUNT(*) FROM dlq").fetchone()[0])
        return {"pending": pending, "inflight": inflight, "dlq": dlq}
