"""Zero-daemon hybrid event broker and correlated W3C trace_id JSONL log lifecycle."""

from __future__ import annotations

from pulse_spine.logs import LogLifecycle
from pulse_spine.pubsub import (
    AsyncPubSub,
    HybridBroker,
    PubSubMessage,
    build_ws_accept_key,
    decode_ws_frame,
    encode_ws_frame,
    format_sse,
)
from pulse_spine.redact import redact_text, redact_value
from pulse_spine.spine import DeadLetterRecord, EventRecord, EventSpine
from pulse_spine.trace import (
    TraceContext,
    current_span_id,
    current_trace_id,
    new_span_id,
    new_trace_id,
    trace_scope,
)

__version__ = "1.0.1"

__all__ = [
    "AsyncPubSub",
    "DeadLetterRecord",
    "EventRecord",
    "EventSpine",
    "HybridBroker",
    "LogLifecycle",
    "PubSubMessage",
    "TraceContext",
    "__version__",
    "build_ws_accept_key",
    "current_span_id",
    "current_trace_id",
    "decode_ws_frame",
    "encode_ws_frame",
    "format_sse",
    "new_span_id",
    "new_trace_id",
    "redact_text",
    "redact_value",
    "trace_scope",
]
