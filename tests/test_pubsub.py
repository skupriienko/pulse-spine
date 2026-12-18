"""Unit tests for AsyncPubSub, SSE, RFC 6455 WebSocket framing, and HybridBroker."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pulse_spine import (
    AsyncPubSub,
    EventSpine,
    HybridBroker,
    build_ws_accept_key,
    decode_ws_frame,
    encode_ws_frame,
    format_sse,
)


def test_sse_and_ws_framing() -> None:
    sse = format_sse("hello\nworld", event="tick", event_id="evt-1")
    assert "id: evt-1\n" in sse
    assert "event: tick\n" in sse
    assert "data: hello\ndata: world\n\n" in sse

    # RFC 6455 Section 1.3 known test vector
    assert build_ws_accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="

    raw = encode_ws_frame(b"pulse-spine", opcode=0x1)
    opcode, payload, consumed = decode_ws_frame(raw)
    assert opcode == 0x1
    assert payload == b"pulse-spine"
    assert consumed == len(raw)


def test_hybrid_broker_fanout(tmp_path: Path) -> None:
    async def _run() -> None:
        broker = HybridBroker(EventSpine(tmp_path / "hybrid.db"), AsyncPubSub())
        received: list[dict[str, object]] = []

        async def _sub() -> None:
            async for msg in broker.pubsub.subscribe("updates"):
                _, ws_bytes, _ = decode_ws_frame(msg.to_ws_frame())
                received.append(json.loads(ws_bytes.decode("utf-8")))
                break

        task = asyncio.create_task(_sub())
        await asyncio.sleep(0.01)
        rec = await broker.emit("updates", {"ok": True})
        await task
        assert len(received) == 1
        assert received[0]["event_id"] == rec.id
        assert broker.spine.stats()["pending"] == 1

    asyncio.run(_run())
