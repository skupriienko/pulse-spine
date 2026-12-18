"""Example 3: Asyncio HybridBroker with SSE and WebSocket frame encoding."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from pulse_spine import AsyncPubSub, EventSpine, HybridBroker, decode_ws_frame


async def run_demo() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        broker = HybridBroker(EventSpine(Path(tmp) / "hybrid.db"), AsyncPubSub())

        async def consumer() -> None:
            async for msg in broker.pubsub.subscribe("alerts"):
                print("SSE frame:\n" + msg.to_sse().strip())
                opcode, payload, _ = decode_ws_frame(msg.to_ws_frame())
                print("WS decoded:", opcode, payload.decode("utf-8"))
                break

        task = asyncio.create_task(consumer())
        await asyncio.sleep(0.01)
        await broker.emit("alerts", {"severity": "high", "service": "ingest"})
        await task


def main() -> None:
    asyncio.run(run_demo())


if __name__ == "__main__":
    main()
