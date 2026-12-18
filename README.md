# pulse-spine

Zero-daemon hybrid event broker (SQLite WAL + Dead-Letter Queue + `asyncio` SSE/WebSocket pub/sub) and correlated W3C `trace_id` JSONL log lifecycle engine with PII-redacted gzip rotation.

- **Zero mandatory runtime dependencies** (`dependencies = []`, Python 3.11+ stdlib only)
- **Durable SQLite WAL Spine (`EventSpine`)**: atomic `publish` / `consume` / `ack` / `nack`, automatic Dead-Letter Queue (DLQ) on `max_retries`, and `replay_dlq`.
- **Live `asyncio` Pub/Sub (`AsyncPubSub`, `HybridBroker`)**: Server-Sent Events (SSE) and RFC 6455 WebSocket framing.
- **W3C Trace Context (`TraceContext`, `trace_scope`)**: `traceparent` parsing/generation with `contextvars` propagation.
- **Correlated JSONL Log Lifecycle (`LogLifecycle`)**: automatic PII & secret redaction (`redact_text`, `redact_value`), gzip rotation by size/age, retention pruning, and `trace_id` querying.
- **CLI & MCP**: `pulse-spine` CLI and `pulse-spine-mcp` stdio JSON-RPC 2.0 server.

## Installation

```bash
pip install pulse-spine
```

For development and property-based testing:

```bash
pip install -e ".[dev]"
```

## Quick Start

```python
from pathlib import Path
from pulse_spine import EventSpine, LogLifecycle, trace_scope

with trace_scope() as ctx:
    spine = EventSpine(Path("events.db"))
    rec = spine.publish("jobs", {"task": "index", "api_key": "REDACTED_API_KEY"})
    logs = LogLifecycle(Path("logs"))
    logs.write("app", "job_queued", fields={"event_id": rec.id})
    print("trace_id:", ctx.trace_id)
```

## When NOT to Use

- **High-throughput distributed clusters (>10k msg/s across hosts):** Use Kafka, NATS JetStream, or RabbitMQ. `pulse-spine` targets single-host or local multi-process workloads backed by SQLite WAL.
- **Multi-region log aggregation:** Use OpenTelemetry Collector + ClickHouse/Loki. `pulse-spine` is a local structured JSONL lifecycle engine with gzip archival.
- **Strict external schema registry enforcement:** Use Protobuf/Avro with Confluent Schema Registry.

## CLI & MCP Usage

```bash
pulse-spine --db events.db publish jobs '{"hello":"world"}'
pulse-spine --db events.db consume jobs --ack
pulse-spine --log-dir logs log-write app "started" --fields '{"user":"alice@example.com"}'
pulse-spine --log-dir logs log-query app --level INFO
pulse-spine-mcp
```
