# pulse-spine

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg?style=flat-square)](https://www.python.org/downloads/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero%20(stdlib)-green.svg?style=flat-square)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-stdio%20JSON--RPC-green.svg?style=flat-square)](src/pulse_spine/)

Zero-daemon hybrid event broker (SQLite WAL + Dead-Letter Queue + `asyncio` SSE/WebSocket pub/sub) and correlated W3C `trace_id` JSONL log lifecycle engine with PII-redacted gzip rotation. Built on Python 3.11+ stdlib only (`dependencies = []`).

## The Problem

Local multi-process tools and agent harnesses rarely need a distributed Kafka/NATS cluster or an OpenTelemetry Collector + Loki stack, yet naive file appends lose durability, lack dead-letter queues, drop W3C `trace_id` correlation, and leak PII/secrets into unrotated logs.

```text
  Producers (CLI / Python / MCP)
                |
        +-------+-------+
        v               v
  [EventSpine]    [LogLifecycle]
  SQLite WAL+DLQ  PII-Redacted JSONL
        |          + Gzip Rotation
        v
  [AsyncPubSub]
  SSE / WebSocket (W3C trace_id)
```

## Quickstart

```python
from pathlib import Path
from pulse_spine import EventSpine, LogLifecycle, trace_scope

with trace_scope() as ctx:
    spine = EventSpine(Path("events.db"))
    rec = spine.publish("jobs", {"task": "index", "api_key": "sk-" + "0" * 24})
    logs = LogLifecycle(Path("logs"))
    logs.write("app", "job_queued", fields={"event_id": rec.id})
    print("trace_id:", ctx.trace_id)
```

## Installation

```bash
pip install pulse-spine
# For development and property-based testing:
pip install -e ".[dev]"
```

## Key Capabilities & CLI / MCP

- **Zero mandatory runtime dependencies** (`dependencies = []`, Python 3.11+ stdlib only)
- **Durable SQLite WAL Spine (`EventSpine`)**: atomic `publish` / `consume` / `ack` / `nack`, automatic Dead-Letter Queue (DLQ) on `max_retries`, and `replay_dlq`.
- **Live `asyncio` Pub/Sub (`AsyncPubSub`, `HybridBroker`)**: Server-Sent Events (SSE) and RFC 6455 WebSocket framing.
- **W3C Trace Context (`TraceContext`, `trace_scope`)**: `traceparent` parsing/generation with `contextvars` propagation.
- **Correlated JSONL Log Lifecycle (`LogLifecycle`)**: automatic PII & secret redaction (`redact_text`, `redact_value`), gzip rotation by size/age, retention pruning, and `trace_id` querying.
- **CLI & MCP**: `pulse-spine` CLI and `pulse-spine-mcp` stdio JSON-RPC 2.0 server.

```bash
pulse-spine --db events.db publish jobs '{"hello":"world"}'
pulse-spine --db events.db consume jobs --ack
pulse-spine --log-dir logs log-write app "started" --fields '{"user":"alice@example.com"}'
pulse-spine --log-dir logs log-query app --level INFO
pulse-spine-mcp
```

## Benchmarks

- Zero external runtime dependencies and zero background daemons.
- Single-host SQLite WAL durability with automatic DLQ replay and bounded gzip archival.

## Competitive Comparison Matrix

| Capability | Kafka / NATS / RabbitMQ | OTel Collector + Loki | `pulse-spine` |
| :--- | :--- | :--- | :--- |
| Zero-Daemon Local Setup | No (requires broker) | No (requires stack) | Yes (SQLite WAL + JSONL) |
| Built-in DLQ + Replay | Yes | N/A | Yes (`replay_dlq`) |
| PII Redaction + Gzip Rotation | Custom | Custom pipelines | Built-in (`LogLifecycle`) |
| Runtime Dependencies | JVM / Go / Erlang | Heavy binary stack | Zero (Python stdlib) |

See [docs/COMPETITIVE_RESEARCH.md](docs/COMPETITIVE_RESEARCH.md).

## When NOT to Use

- **High-throughput distributed clusters (>10k msg/s across hosts):** Use Kafka, NATS JetStream, or RabbitMQ. `pulse-spine` targets single-host or local multi-process workloads backed by SQLite WAL.
- **Multi-region log aggregation:** Use OpenTelemetry Collector + ClickHouse/Loki. `pulse-spine` is a local structured JSONL lifecycle engine with gzip archival.
- **Strict external schema registry enforcement:** Use Protobuf/Avro with Confluent Schema Registry.

## Documentation & Verification

- Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Competitive Research: [docs/COMPETITIVE_RESEARCH.md](docs/COMPETITIVE_RESEARCH.md)

## License

See repository license files.
