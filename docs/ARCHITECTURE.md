# Architecture — `pulse-spine`

**`pulse-spine`** (`v1.0.1`, `Apache-2.0`, `requires-python = ">=3.11"`, `dependencies = []`) is a **zero-daemon hybrid event broker** (`SQLite WAL` + dead-letter queue + `asyncio` SSE/WebSocket pub/sub) and **correlated W3C `trace_id` JSONL log lifecycle engine** with PII-redacted gzip rotation and a Stdio MCP server (`pulse-spine-mcp`).

## Dual-Plane System Topology

```text
+------------------------------------------------------------------------------+
|                       Client & Agent Entrypoints                             |
|   CLI: pulse-spine (pulse_spine.cli:main)  |  MCP: pulse-spine-mcp           |
+--------------------------------------+---------------------------------------+
                                       |
                                       v
+------------------------------------------------------------------------------+
|                  Python Control Plane (src/pulse_spine/)                     |
|   Hybrid Event Broker      — SQLite WAL persistence + DLQ + retry bounds     |
|   Async Pub/Sub Fan-Out    — asyncio SSE & WebSocket subscriber streams      |
|   W3C Trace Context        — correlated `trace_id` across emitted events     |
|   JSONL Log Lifecycle      — PII redaction + gzip log rotation               |
+--------------------+----------------------------------+----------------------+
                     |                                  |
                     v                                  v
+------------------------------------+  +--------------------------------------+
|   SQLite WAL Durable Queue & DLQ   |  |   PII-Redacted JSONL Audit Archive   |
|   Transactional ack/nack/retry     |  |   W3C trace_id correlation           |
|   Dead-letter isolation            |  |   Bounded gzip rotation              |
+--------------------+---------------+  +------------------+-------------------+
                     |                                     |
                     +------------------+------------------+
                                        v
+------------------------------------------------------------------------------+
|           Live Subscribers (SSE / WebSocket) & Replay / Audit Tools          |
|   Zero external brokers (no Kafka/RabbitMQ/Redis daemon required)            |
+------------------------------------------------------------------------------+
```

## Core Subsystems

### 1. SQLite WAL Durable Event Broker
- Persists events transactionally inside SQLite configured in WAL mode (`Write-Ahead Logging`) with **zero external daemon processes** and **zero runtime Python dependencies** (`dependencies = []`).
- Guarantees crash-safe durability across local single-node services and multi-agent CLI harnesses.

### 2. Dead-Letter Queue (DLQ) & Retry Isolation
- Failed event deliveries transition deterministically into a dead-letter queue after exhausting configured retry bounds.
- Prevents poison-pill messages from stalling active consumer streams or silently disappearing.

### 3. `asyncio` SSE & WebSocket Pub/Sub Fan-Out
- Streams live events over Server-Sent Events (SSE) and WebSockets using standard-library `asyncio` primitives.
- Enables real-time observability dashboards and local workbench UIs without deploying Redis Pub/Sub or Kafka.

### 4. W3C `trace_id` Correlated JSONL Logging
- Attaches W3C Trace Context `trace_id` identifiers across event publications, retries, and log entries.
- Makes multi-step agent execution DAGs traceable end-to-end without requiring a separate collector cluster.

### 5. PII-Redacted Gzip Rotation
- Scrubs sensitive credential/PII patterns prior to archival rotation.
- Compresses rotated JSONL segments with `gzip` to bound local disk usage on long-running developer machines and CI runners.

## Key Source Modules & Symbols

| Module / Path | Primary Responsibility | Key Symbols / Contracts |
| :--- | :--- | :--- |
| `src/pulse_spine/` | Core broker, pub/sub, trace lifecycle & PII redaction | `mutmut` target package |
| `src/pulse_spine/cli.py` | CLI entrypoint | `pulse_spine.cli:main` (`pulse-spine`) |
| `src/pulse_spine/mcp_server.py` | Stdio MCP server entrypoint | `pulse_spine.mcp_server:main` (`pulse-spine-mcp`) |
| `src/pulse_spine/py.typed` | PEP 561 strict typing marker | `mypy --strict` (`python_version = "3.11"`) |
| `tests/` | Unit, integration & property suites | `pytest -W error`, `hypothesis>=6.100.0` |

## AIAG-VDA FMEA Failure Mode Matrix

| Failure Mode | Potential Effect | Severity | Occurrence | Detection | Mitigation |
| :--- | :--- | :---: | :---: | :---: | :--- |
| Poison-pill event stalls queue | Head-of-line blocking | High | Medium | High | Dead-letter queue (DLQ) isolation after bounded retries |
| Process crash mid-dispatch | Lost in-flight event | High | Low | High | SQLite WAL durable persistence prior to ack |
| PII/secret written into JSONL log | Credential exposure in logs | High | Medium | High | PII-redaction pass prior to persistence & rotation |
| Unbounded JSONL log growth | Disk exhaustion | Medium | High | High | Automated `gzip` log rotation |
| Broken trace correlation across steps | Blind root-cause debugging | Medium | Medium | Medium | W3C `trace_id` propagation on every event |
| Slow SSE/WebSocket subscriber | Backpressure on producer | Medium | Medium | Medium | `asyncio` decoupled fan-out queues |
| Malformed event envelope | Consumer crash | Medium | Low | High | Deterministic schema validation on ingest |
| Multi-host distributed consensus misuse | Split-brain state | High | Low | Medium | Single-node WAL boundary documented; use Temporal/Kafka for multi-host |

## Verification & Quality Gates

- **Tests:** `pytest` (`minversion = "8.0"`, `testpaths = ["tests"]`, `addopts = "-W error"`, `pythonpath = ["src"]`, `hypothesis>=6.100.0`).
- **Static Checks:** `ruff` (`line-length = 100`, `target-version = "py311"`, `select = ["E", "F", "I", "UP", "B", "SIM"]`), `mypy` (`strict = true`).
- **Mutation Testing:** `mutmut` targeting `src/pulse_spine`.
- **License:** `Apache-2.0` (`LICENSE`).

## Operational & Scope Boundaries

- `pulse-spine` is built for **zero-daemon, single-node** local services, CLI harnesses, and multi-agent workflows needing durable SQLite WAL events, DLQ, SSE/WebSocket streaming, and W3C-correlated PII-redacted JSONL logs.
- It does **not** provide multi-region distributed consensus, Raft/Paxos replication, or hosted OTLP UI dashboards.

## Appendix: Package Metadata

- **Version:** `1.0.1` (`Development Status :: 5 - Production/Stable`).
- **Entrypoints:** `pulse-spine = "pulse_spine.cli:main"`, `pulse-spine-mcp = "pulse_spine.mcp_server:main"`.
- **Python Support:** `3.11`, `3.12`, `3.13`, `3.14` (`dependencies = []`).
- **Repository:** `https://github.com/skupriienko/pulse-spine`.
- **Issue Tracker:** `https://github.com/skupriienko/pulse-spine/issues`.
- **Build System:** `setuptools>=75.0.0`, `wheel`.
- **Keywords:** `event-broker`, `sqlite-wal`, `dead-letter-queue`, `w3c-trace-context`, `jsonl`, `pii-redaction`, `sse`, `websocket`, `mcp`.
- **Zero-Daemon Guarantee:** No Kafka, RabbitMQ, Redis, or Docker container required.
- **Auditability:** Append-only W3C-correlated JSONL records with bounded `gzip` rotation.
- **Concurrency:** SQLite WAL allows concurrent readers alongside durable single-writer transactions.
- **Pub/Sub Transport:** Built-in `asyncio` SSE and WebSocket streaming.
- **MCP Integration:** `pulse-spine-mcp` exposes deterministic event/log inspection over Stdio JSON-RPC 2.0.
- **Maintainer:** Serhii Kupriienko (`@skupriienko`).
- **Documentation Sync:** Keep `README.md` and `docs/COMPETITIVE_RESEARCH.md` synchronized at release.
- **Security Hygiene:** Redact secrets/PII before rotating JSONL archives.
- **Testing Discipline:** Strict `-W error` mode catches deprecation and resource warnings in CI.
- **Mutation Coverage:** `mutmut` enforces fault-detection rigor across `src/pulse_spine`.
- **Type Safety:** `mypy --strict` verified with `py.typed` exported.
- **Release Readiness:** `build>=1.2.0` and `twine>=5.0.0` declared under `[project.optional-dependencies].dev`.
