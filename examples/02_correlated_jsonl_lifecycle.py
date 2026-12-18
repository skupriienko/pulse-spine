"""Example 2: Correlated W3C trace_id JSONL log lifecycle with PII redaction and gzip rotation."""

from __future__ import annotations

import tempfile
from pathlib import Path

from pulse_spine import LogLifecycle, trace_scope


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        logs = LogLifecycle(Path(tmp) / "logs", max_bytes=1024)
        with trace_scope() as ctx:
            logs.write(
                "api",
                "user_login",
                fields={"email": "dev@example.org", "token": "REDACTED_GH_TOKEN"},
            )
            rotated = logs.rotate("api", force=True)
            records = logs.query("api", trace_id=ctx.trace_id, include_archives=True)
            print("Rotated archive:", rotated)
            print("Redacted record:", records[0])


if __name__ == "__main__":
    main()
