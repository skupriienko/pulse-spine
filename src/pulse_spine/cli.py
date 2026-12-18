"""Command-line interface for pulse-spine."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pulse_spine.logs import LogLifecycle
from pulse_spine.spine import EventSpine
from pulse_spine.trace import new_trace_id


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulse-spine",
        description="Zero-daemon SQLite WAL event broker & W3C trace_id JSONL log lifecycle CLI.",
    )
    parser.add_argument(
        "--db", type=Path, default=Path("pulse-spine.db"), help="SQLite WAL db path"
    )
    parser.add_argument(
        "--log-dir", type=Path, default=Path("pulse-logs"), help="JSONL log directory"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_pub = sub.add_parser("publish", help="Publish an event to a topic")
    p_pub.add_argument("topic")
    p_pub.add_argument("payload", help="JSON object payload")
    p_pub.add_argument("--trace-id", default=None)
    p_pub.add_argument("--max-retries", type=int, default=3)

    p_con = sub.add_parser("consume", help="Consume available events from a topic")
    p_con.add_argument("topic")
    p_con.add_argument("--limit", type=int, default=10)
    p_con.add_argument("--ack", action="store_true", help="Acknowledge consumed events immediately")

    p_dlq = sub.add_parser("dlq", help="List or replay dead-lettered events")
    p_dlq.add_argument("--topic", default=None)
    p_dlq.add_argument("--replay", default=None, help="Event ID to replay from DLQ")

    sub.add_parser("stats", help="Show SQLite WAL queue & DLQ counts")
    sub.add_parser("trace-new", help="Generate a fresh W3C 32-hex trace_id")

    p_lw = sub.add_parser("log-write", help="Write a PII-redacted JSONL log record")
    p_lw.add_argument("channel")
    p_lw.add_argument("event")
    p_lw.add_argument("--level", default="INFO")
    p_lw.add_argument("--trace-id", default=None)
    p_lw.add_argument("--fields", default="{}")

    p_lq = sub.add_parser("log-query", help="Query JSONL logs by trace_id or level")
    p_lq.add_argument("channel")
    p_lq.add_argument("--trace-id", default=None)
    p_lq.add_argument("--level", default=None)
    p_lq.add_argument("--limit", type=int, default=50)
    p_lq.add_argument("--archives", action="store_true")

    p_lr = sub.add_parser("log-rotate", help="Gzip-rotate a JSONL log channel")
    p_lr.add_argument("channel")
    p_lr.add_argument("--force", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "trace-new":
        print(json.dumps({"trace_id": new_trace_id()}))
        return 0

    if args.command in {"publish", "consume", "dlq", "stats"}:
        spine = EventSpine(args.db)
        if args.command == "publish":
            payload_obj: dict[str, Any] = json.loads(args.payload)
            rec = spine.publish(
                args.topic,
                payload_obj,
                trace_id=args.trace_id,
                max_retries=args.max_retries,
            )
            print(json.dumps({"id": rec.id, "topic": rec.topic, "trace_id": rec.trace_id}))
            return 0

        if args.command == "consume":
            items = spine.consume(args.topic, limit=args.limit)
            out = []
            for item in items:
                if args.ack:
                    spine.ack(item.id)
                out.append(
                    {
                        "id": item.id,
                        "topic": item.topic,
                        "trace_id": item.trace_id,
                        "attempts": item.attempts,
                        "payload": item.payload,
                    }
                )
            print(json.dumps(out))
            return 0

        if args.command == "dlq":
            if args.replay:
                ok = spine.replay_dlq(args.replay)
                print(json.dumps({"replayed": ok, "event_id": args.replay}))
                return 0 if ok else 1
            dlq_items = spine.list_dlq(topic=args.topic)
            print(
                json.dumps(
                    [
                        {
                            "id": d.id,
                            "topic": d.topic,
                            "trace_id": d.trace_id,
                            "attempts": d.attempts,
                            "last_error": d.last_error,
                        }
                        for d in dlq_items
                    ]
                )
            )
            return 0

        if args.command == "stats":
            print(json.dumps(spine.stats()))
            return 0

    logs = LogLifecycle(args.log_dir)
    if args.command == "log-write":
        fields_obj: dict[str, Any] = json.loads(args.fields)
        written = logs.write(
            args.channel,
            args.event,
            level=args.level,
            trace_id=args.trace_id,
            fields=fields_obj,
        )
        print(json.dumps(written))
        return 0

    if args.command == "log-query":
        found = logs.query(
            args.channel,
            trace_id=args.trace_id,
            level=args.level,
            limit=args.limit,
            include_archives=args.archives,
        )
        print(json.dumps(found))
        return 0

    if args.command == "log-rotate":
        rotated = logs.rotate(args.channel, force=args.force)
        print(json.dumps({"rotated": str(rotated) if rotated else None}))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
