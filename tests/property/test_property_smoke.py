"""Property tier smoke test for pulse-spine."""

import pulse_spine


def test_property_tier_import() -> None:
    assert pulse_spine is not None
