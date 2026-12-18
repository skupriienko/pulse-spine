"""Zero-dependency asyncio pub/sub with SSE and RFC 6455 WebSocket framing."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import struct
from collections import defaultdict
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from pulse_spine.spine import EventRecord, EventSpine

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


@dataclass(frozen=True, slots=True)
class PubSubMessage:
    """In-memory pub/sub message delivered to asyncio subscribers."""

    topic: str
    event_id: str
    trace_id: str
    payload: dict[str, Any]

    def to_sse(self) -> str:
        """Encode message as an RFC-compliant Server-Sent Events (SSE) frame."""
        data = json.dumps(
            {"event_id": self.event_id, "trace_id": self.trace_id, "payload": self.payload},
            sort_keys=True,
            separators=(",", ":"),
        )
        return format_sse(data, event=self.topic, event_id=self.event_id)

    def to_ws_frame(self) -> bytes:
        """Encode message as an unmasked RFC 6455 WebSocket text frame."""
        data = json.dumps(
            {
                "topic": self.topic,
                "event_id": self.event_id,
                "trace_id": self.trace_id,
                "payload": self.payload,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return encode_ws_frame(data.encode("utf-8"), opcode=0x1)


def format_sse(data: str, *, event: str | None = None, event_id: str | None = None) -> str:
    """Format a Server-Sent Events (SSE) frame."""
    lines: list[str] = []
    if event_id:
        lines.append(f"id: {event_id}")
    if event:
        lines.append(f"event: {event}")
    for line in data.splitlines() or [""]:
        lines.append(f"data: {line}")
    return "\n".join(lines) + "\n\n"


def build_ws_accept_key(sec_websocket_key: str) -> str:
    """Compute the RFC 6455 `Sec-WebSocket-Accept` header value."""
    digest = hashlib.sha1(
        (sec_websocket_key.strip() + _WS_GUID).encode("ascii"),
        usedforsecurity=False,
    ).digest()
    return base64.b64encode(digest).decode("ascii")


def encode_ws_frame(payload: bytes, *, opcode: int = 0x1, fin: bool = True) -> bytes:
    """Encode an unmasked server-to-client RFC 6455 WebSocket frame."""
    first_byte = (0x80 if fin else 0x00) | (opcode & 0x0F)
    length = len(payload)
    if length < 126:
        header = struct.pack("!BB", first_byte, length)
    elif length < 65536:
        header = struct.pack("!BBH", first_byte, 126, length)
    else:
        header = struct.pack("!BBQ", first_byte, 127, length)
    return header + payload


def decode_ws_frame(raw: bytes) -> tuple[int, bytes, int]:
    """Decode a single RFC 6455 WebSocket frame.

    Returns `(opcode, payload_bytes, bytes_consumed)`.
    Raises `ValueError` if `raw` is incomplete or malformed.
    """
    if len(raw) < 2:
        raise ValueError("Incomplete WebSocket frame header")
    b0, b1 = raw[0], raw[1]
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F
    offset = 2

    if length == 126:
        if len(raw) < offset + 2:
            raise ValueError("Incomplete 16-bit WebSocket length")
        (length,) = struct.unpack("!H", raw[offset : offset + 2])
        offset += 2
    elif length == 127:
        if len(raw) < offset + 8:
            raise ValueError("Incomplete 64-bit WebSocket length")
        (length,) = struct.unpack("!Q", raw[offset : offset + 8])
        offset += 8

    mask_key = b""
    if masked:
        if len(raw) < offset + 4:
            raise ValueError("Incomplete WebSocket mask key")
        mask_key = raw[offset : offset + 4]
        offset += 4

    if len(raw) < offset + length:
        raise ValueError("Incomplete WebSocket payload")

    payload = bytearray(raw[offset : offset + length])
    if masked:
        for i in range(length):
            payload[i] ^= mask_key[i % 4]
    return opcode, bytes(payload), offset + length


class AsyncPubSub:
    """In-process asyncio fan-out broker for SSE and WebSocket streams."""

    def __init__(self, *, max_queue_size: int = 256) -> None:
        self._max_queue_size = max_queue_size
        self._subscribers: dict[str, set[asyncio.Queue[PubSubMessage]]] = defaultdict(set)

    async def publish(self, message: PubSubMessage) -> int:
        """Fan out `message` to all active subscribers on `message.topic`."""
        delivered = 0
        for queue in list(self._subscribers.get(message.topic, ())):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            await queue.put(message)
            delivered += 1
        return delivered

    async def subscribe(self, topic: str) -> AsyncIterator[PubSubMessage]:
        """Yield messages published to `topic` until the caller cancels."""
        queue: asyncio.Queue[PubSubMessage] = asyncio.Queue(maxsize=self._max_queue_size)
        self._subscribers[topic].add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self._subscribers[topic].discard(queue)

    def subscriber_count(self, topic: str) -> int:
        """Return active subscriber count for `topic`."""
        return len(self._subscribers.get(topic, ()))


class HybridBroker:
    """Combines durable SQLite WAL `EventSpine` with live `AsyncPubSub` fan-out."""

    def __init__(self, spine: EventSpine, pubsub: AsyncPubSub | None = None) -> None:
        self.spine = spine
        self.pubsub = pubsub or AsyncPubSub()

    async def emit(
        self,
        topic: str,
        payload: dict[str, Any],
        *,
        trace_id: str | None = None,
        max_retries: int = 3,
    ) -> EventRecord:
        """Persist to durable SQLite WAL spine and fan out to live asyncio subscribers."""
        record = self.spine.publish(topic, payload, trace_id=trace_id, max_retries=max_retries)
        await self.pubsub.publish(
            PubSubMessage(
                topic=record.topic,
                event_id=record.id,
                trace_id=record.trace_id,
                payload=record.payload,
            )
        )
        return record
