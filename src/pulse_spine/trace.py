"""W3C Trace Context (`traceparent`) correlation helpers using contextvars."""

from __future__ import annotations

import contextlib
import contextvars
import re
import secrets
from collections.abc import Iterator
from dataclasses import dataclass

_TRACEPARENT_RE = re.compile(
    r"^(?P<version>[0-9a-f]{2})-(?P<trace_id>[0-9a-f]{32})-"
    r"(?P<span_id>[0-9a-f]{16})-(?P<flags>[0-9a-f]{2})$"
)
_HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
_HEX16_RE = re.compile(r"^[0-9a-f]{16}$")

_current_trace_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "pulse_trace_id", default=""
)
_current_span_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "pulse_span_id", default=""
)


def new_trace_id() -> str:
    """Generate a non-zero 32-hex-char W3C trace ID."""
    while True:
        val = secrets.token_hex(16)
        if val != "0" * 32:
            return val


def new_span_id() -> str:
    """Generate a non-zero 16-hex-char W3C span ID."""
    while True:
        val = secrets.token_hex(8)
        if val != "0" * 16:
            return val


@dataclass(frozen=True, slots=True)
class TraceContext:
    """Immutable W3C Trace Context representation."""

    trace_id: str
    span_id: str
    flags: str = "01"
    version: str = "00"

    def __post_init__(self) -> None:
        if not _HEX32_RE.match(self.trace_id) or self.trace_id == "0" * 32:
            raise ValueError(f"Invalid W3C trace_id: {self.trace_id!r}")
        if not _HEX16_RE.match(self.span_id) or self.span_id == "0" * 16:
            raise ValueError(f"Invalid W3C span_id: {self.span_id!r}")
        if len(self.flags) != 2 or len(self.version) != 2:
            raise ValueError("version and flags must be 2 hex characters")

    @property
    def traceparent(self) -> str:
        """Format as W3C `traceparent` header value."""
        return f"{self.version}-{self.trace_id}-{self.span_id}-{self.flags}"

    @classmethod
    def create(cls, trace_id: str | None = None, flags: str = "01") -> TraceContext:
        """Create a fresh TraceContext or child span under an existing trace_id."""
        return cls(
            trace_id=trace_id if trace_id else new_trace_id(),
            span_id=new_span_id(),
            flags=flags,
        )

    @classmethod
    def parse(cls, header: str) -> TraceContext:
        """Parse a W3C `traceparent` header string."""
        m = _TRACEPARENT_RE.match(header.strip().lower())
        if m is None:
            raise ValueError(f"Malformed W3C traceparent header: {header!r}")
        if m.group("version") == "ff":
            raise ValueError("W3C traceparent version 'ff' is invalid")
        return cls(
            version=m.group("version"),
            trace_id=m.group("trace_id"),
            span_id=m.group("span_id"),
            flags=m.group("flags"),
        )


def current_trace_id() -> str:
    """Return the active trace_id from contextvars, or empty string if unset."""
    return _current_trace_id.get()


def current_span_id() -> str:
    """Return the active span_id from contextvars, or empty string if unset."""
    return _current_span_id.get()


@contextlib.contextmanager
def trace_scope(
    trace_id: str | None = None,
    *,
    span_id: str | None = None,
    traceparent: str | None = None,
) -> Iterator[TraceContext]:
    """Bind a W3C TraceContext to the current execution context."""
    if traceparent is not None:
        ctx = TraceContext.parse(traceparent)
        ctx = TraceContext(trace_id=ctx.trace_id, span_id=span_id or new_span_id(), flags=ctx.flags)
    else:
        resolved_tid = trace_id or current_trace_id() or new_trace_id()
        ctx = TraceContext(trace_id=resolved_tid, span_id=span_id or new_span_id())
    t_tok = _current_trace_id.set(ctx.trace_id)
    s_tok = _current_span_id.set(ctx.span_id)
    try:
        yield ctx
    finally:
        _current_trace_id.reset(t_tok)
        _current_span_id.reset(s_tok)
