"""Stdio JSON-RPC 2.0 MCP server for pulse-spine."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pulse_spine.logs import LogLifecycle
from pulse_spine.spine import EventSpine

_TOOLS: list[dict[str, Any]] = [
    {
        "name": "spine_publish",
        "description": "Publish a durable event to the SQLite WAL event spine.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "db_path": {"type": "string"},
                "topic": {"type": "string"},
                "payload": {"type": "object"},
                "trace_id": {"type": "string"},
            },
            "required": ["db_path", "topic", "payload"],
        },
    },
    {
        "name": "spine_consume",
        "description": "Consume pending events from a topic on the SQLite WAL spine.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "db_path": {"type": "string"},
                "topic": {"type": "string"},
                "limit": {"type": "integer"},
                "ack": {"type": "boolean"},
            },
            "required": ["db_path", "topic"],
        },
    },
    {
        "name": "log_write",
        "description": "Write a PII-redacted, W3C trace_id correlated JSONL log entry.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "log_dir": {"type": "string"},
                "channel": {"type": "string"},
                "event": {"type": "string"},
                "level": {"type": "string"},
                "trace_id": {"type": "string"},
                "fields": {"type": "object"},
            },
            "required": ["log_dir", "channel", "event"],
        },
    },
    {
        "name": "log_query",
        "description": "Query JSONL logs by trace_id or level.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "log_dir": {"type": "string"},
                "channel": {"type": "string"},
                "trace_id": {"type": "string"},
                "level": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["log_dir", "channel"],
        },
    },
]


def handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP request."""
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "pulse-spine-mcp", "version": "1.0.1"},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": _TOOLS}}

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            result_obj: Any
            if name == "spine_publish":
                spine = EventSpine(Path(args["db_path"]))
                rec = spine.publish(
                    args["topic"],
                    args["payload"],
                    trace_id=args.get("trace_id"),
                )
                result_obj = {"id": rec.id, "topic": rec.topic, "trace_id": rec.trace_id}
            elif name == "spine_consume":
                spine = EventSpine(Path(args["db_path"]))
                items = spine.consume(args["topic"], limit=int(args.get("limit", 10)))
                if args.get("ack"):
                    for item in items:
                        spine.ack(item.id)
                result_obj = [
                    {
                        "id": i.id,
                        "topic": i.topic,
                        "trace_id": i.trace_id,
                        "payload": i.payload,
                    }
                    for i in items
                ]
            elif name == "log_write":
                logs = LogLifecycle(Path(args["log_dir"]))
                result_obj = logs.write(
                    args["channel"],
                    args["event"],
                    level=args.get("level", "INFO"),
                    trace_id=args.get("trace_id"),
                    fields=args.get("fields"),
                )
            elif name == "log_query":
                logs = LogLifecycle(Path(args["log_dir"]))
                result_obj = logs.query(
                    args["channel"],
                    trace_id=args.get("trace_id"),
                    level=args.get("level"),
                    limit=int(args.get("limit", 50)),
                )
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {name}"},
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(result_obj)}]},
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unknown method: {method}"},
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pulse-spine-mcp",
        description="Stdio JSON-RPC 2.0 MCP server for pulse-spine.",
    )
    parser.add_argument("--version", action="version", version="pulse-spine-mcp 1.0.1")
    parser.parse_args(argv)
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        req = json.loads(raw)
        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
