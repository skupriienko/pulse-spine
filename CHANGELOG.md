# Changelog

## [1.0.1] - 2026-12-22

- Add Python 3.14 and Typing :: Typed classifiers, explicit pulse_spine py.typed package-data, build/twine dev extras, and synchronize version 1.0.1.

## [1.0.0] - 2026-12-18

### Added
- Zero-daemon SQLite WAL durable event broker (`EventSpine`) with Dead-Letter Queue (DLQ), retry limits, and replay.
- `asyncio` SSE and RFC 6455 WebSocket pub/sub framing (`AsyncPubSub`, `format_sse`, `encode_ws_frame`, `decode_ws_frame`).
- W3C `traceparent` / `trace_id` correlation (`TraceContext`, `trace_scope`).
- PII-redacted JSONL log lifecycle engine (`LogLifecycle`) with size/age gzip rotation, retention pruning, and structured query.
- `pulse-spine` CLI and `pulse-spine-mcp` stdio JSON-RPC 2.0 MCP server.
