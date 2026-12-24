"""Feature flags (M17): known keys, defaults, and the unknown-key guard."""

import uuid

import pytest

from relay_api.domain.flags import DEFAULTS, KNOWN_FLAGS, set_flag


def test_defaults_cover_every_known_flag() -> None:
    assert set(DEFAULTS) == KNOWN_FLAGS
    assert all(DEFAULTS.values())
    assert {"tasks.accept", "tool.safe_public_fetch", "tool.browser_action"} <= KNOWN_FLAGS


async def test_set_flag_rejects_unknown_key_before_touching_the_connection() -> None:
    with pytest.raises(ValueError, match="tool.ocr"):
        await set_flag(None, "tool.ocr", False, uuid.uuid4())  # type: ignore[arg-type]
