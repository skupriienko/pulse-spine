"""Property-based tests using hypothesis for pulse-spine."""

from __future__ import annotations

import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from pulse_spine import EventSpine, TraceContext, decode_ws_frame, encode_ws_frame, redact_text


@given(st.binary(min_size=0, max_size=70000))
@settings(max_examples=40)
def test_ws_frame_roundtrip_property(payload: bytes) -> None:
    encoded = encode_ws_frame(payload, opcode=0x2)
    opcode, decoded, consumed = decode_ws_frame(encoded)
    assert opcode == 0x2
    assert decoded == payload
    assert consumed == len(encoded)


@given(st.from_regex(r"[0-9a-f]{32}", fullmatch=True).filter(lambda s: s != "0" * 32))
@settings(max_examples=30)
def test_traceparent_roundtrip_property(trace_id: str) -> None:
    ctx = TraceContext.create(trace_id=trace_id)
    parsed = TraceContext.parse(ctx.traceparent)
    assert parsed.trace_id == trace_id
    assert parsed.traceparent == ctx.traceparent


@given(
    st.text(
        alphabet=st.characters(
            whitelist_categories=("Ll", "Lu", "Nd"), min_codepoint=32, max_codepoint=126
        ),
        min_size=1,
        max_size=40,
    )
)
@settings(max_examples=25)
def test_redact_text_strips_github_tokens(suffix: str) -> None:
    token = "ghp_" + "A" * 20 + suffix
    redacted = redact_text(f"prefix {token} suffix")
    assert "ghp_" not in redacted
    assert "[REDACTED_GITHUB_TOKEN]" in redacted


@given(
    st.dictionaries(
        st.text(min_size=1, max_size=12),
        st.integers(-1000, 1000),
        min_size=1,
        max_size=5,
    )
)
@settings(max_examples=15)
def test_spine_publish_consume_preserves_int_payload(payload: dict[str, int]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        spine = EventSpine(Path(tmp) / "prop.db")
        rec = spine.publish("prop", payload)
        consumed = spine.consume("prop", limit=1)
        assert len(consumed) == 1
        assert consumed[0].id == rec.id
        assert consumed[0].payload == payload
