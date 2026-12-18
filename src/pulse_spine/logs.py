"""Correlated W3C trace_id JSONL log lifecycle with PII redaction and gzip rotation."""

from __future__ import annotations

import gzip
import json
import os
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pulse_spine.redact import redact_value
from pulse_spine.trace import current_span_id, current_trace_id, new_trace_id

DEFAULT_MAX_BYTES = 10_485_760  # 10 MiB
DEFAULT_MAX_AGE_DAYS = 7
DEFAULT_RETENTION_DAYS = 90


class LogLifecycle:
    """Manages structured JSONL log channels with PII redaction, gzip rotation, and pruning."""

    def __init__(
        self,
        log_dir: Path | str,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_age_days: int = DEFAULT_MAX_AGE_DAYS,
        retention_days: int = DEFAULT_RETENTION_DAYS,
    ) -> None:
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.archive_dir = self.log_dir / "archive"
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_bytes
        self.max_age_days = max_age_days
        self.retention_days = retention_days

    def channel_path(self, channel: str) -> Path:
        """Return the active `.jsonl` file path for `channel`."""
        safe = "".join(ch for ch in channel if ch.isalnum() or ch in ("-", "_")) or "default"
        return self.log_dir / f"{safe}.jsonl"

    def write(
        self,
        channel: str,
        event: str,
        *,
        level: str = "INFO",
        trace_id: str | None = None,
        span_id: str | None = None,
        fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append a PII-redacted, W3C-trace-correlated JSONL record to `channel`."""
        tid = trace_id or current_trace_id() or new_trace_id()
        sid = span_id or current_span_id()
        clean_fields = redact_value(fields or {})
        record: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "level": level.upper(),
            "channel": channel,
            "event": redact_value(event),
            "trace_id": tid,
        }
        if sid:
            record["span_id"] = sid
        if clean_fields:
            record["fields"] = clean_fields

        path = self.channel_path(channel)
        line = json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)

        if path.stat().st_size >= self.max_bytes:
            self.rotate(channel, force=True)

        return record

    def rotate(self, channel: str, *, force: bool = False) -> Path | None:
        """Gzip-rotate `channel` if it exceeds `max_bytes` or `max_age_days` (or `force=True`)."""
        path = self.channel_path(channel)
        if not path.is_file() or path.stat().st_size == 0:
            return None

        stat = path.stat()
        age_seconds = time.time() - stat.st_mtime
        if not force and stat.st_size < self.max_bytes and age_seconds < self.max_age_days * 86400:
            return None

        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        dest = self.archive_dir / f"{path.stem}-{stamp}.jsonl.gz"
        counter = 1
        while dest.exists():
            dest = self.archive_dir / f"{path.stem}-{stamp}-{counter}.jsonl.gz"
            counter += 1

        tmp_gz = self.archive_dir / f".{dest.name}.tmp"
        with path.open("rb") as src_fh, gzip.open(tmp_gz, "wb", compresslevel=6) as gz_fh:
            shutil.copyfileobj(src_fh, gz_fh)
        os.replace(tmp_gz, dest)
        path.write_text("", encoding="utf-8")
        return dest

    def prune_archives(self) -> list[Path]:
        """Delete `.jsonl.gz` archives older than `retention_days`."""
        cutoff = time.time() - self.retention_days * 86400
        removed: list[Path] = []
        for gz_path in sorted(self.archive_dir.glob("*.jsonl.gz")):
            if gz_path.stat().st_mtime < cutoff:
                gz_path.unlink()
                removed.append(gz_path)
        return removed

    def query(
        self,
        channel: str,
        *,
        trace_id: str | None = None,
        level: str | None = None,
        limit: int = 100,
        include_archives: bool = False,
    ) -> list[dict[str, Any]]:
        """Query structured JSONL records matching `trace_id` and/or `level`."""
        matches: list[dict[str, Any]] = []
        target_level = level.upper() if level else None

        def _scan_lines(lines: list[str]) -> None:
            for raw in lines:
                raw_s = raw.strip()
                if not raw_s:
                    continue
                try:
                    item = json.loads(raw_s)
                except json.JSONDecodeError:
                    continue
                if trace_id and item.get("trace_id") != trace_id:
                    continue
                if target_level and str(item.get("level", "")).upper() != target_level:
                    continue
                matches.append(item)

        if include_archives:
            prefix = f"{self.channel_path(channel).stem}-"
            for gz_path in sorted(self.archive_dir.glob(f"{prefix}*.jsonl.gz")):
                with gzip.open(gz_path, "rt", encoding="utf-8") as gz_fh:
                    _scan_lines(gz_fh.readlines())

        active = self.channel_path(channel)
        if active.is_file():
            _scan_lines(active.read_text(encoding="utf-8").splitlines())

        if limit > 0 and len(matches) > limit:
            return matches[-limit:]
        return matches
