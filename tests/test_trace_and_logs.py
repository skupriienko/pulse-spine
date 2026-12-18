"""Unit tests for W3C TraceContext, PII redaction, and LogLifecycle."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from pulse_spine import LogLifecycle, TraceContext, current_trace_id, trace_scope


def test_traceparent_roundtrip_and_scope() -> None:
    ctx = TraceContext.create()
    parsed = TraceContext.parse(ctx.traceparent)
    assert parsed.trace_id == ctx.trace_id
    assert parsed.span_id == ctx.span_id

    assert current_trace_id() == ""
    with trace_scope(traceparent=ctx.traceparent) as scoped:
        assert current_trace_id() == ctx.trace_id
        assert scoped.span_id != ctx.span_id
    assert current_trace_id() == ""


def test_traceparent_invalid() -> None:
    with pytest.raises(ValueError):
        TraceContext.parse("invalid-header")
    with pytest.raises(ValueError):
        TraceContext.parse("ff-" + "a" * 32 + "-" + "b" * 16 + "-01")


def test_log_lifecycle_redaction_rotation_and_prune(tmp_path: Path) -> None:
    logs = LogLifecycle(tmp_path / "logs", max_bytes=200, retention_days=1)
    with trace_scope() as ctx:
        r1 = logs.write(
            "app",
            "login alice@example.com with " + "AKIA" + "1234567890ABCDEF",
            fields={"password": "hunter2", "ip": "10.0.0.1"},
        )
        assert r1["trace_id"] == ctx.trace_id
        assert "[REDACTED_EMAIL]" in r1["event"]
        assert "[REDACTED_AWS_KEY]" in r1["event"]
        assert r1["fields"]["password"] == "[REDACTED]"

        logs.write("app", "second event " + "x" * 150)

    archives = list((tmp_path / "logs" / "archive").glob("*.jsonl.gz"))
    assert len(archives) >= 1

    found = logs.query("app", trace_id=ctx.trace_id, include_archives=True)
    assert len(found) == 2

    old_ts = time.time() - 5 * 86400
    for gz in archives:
        os.utime(gz, (old_ts, old_ts))
    removed = logs.prune_archives()
    assert len(removed) == len(archives)
