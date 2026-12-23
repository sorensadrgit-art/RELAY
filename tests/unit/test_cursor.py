import uuid
from datetime import UTC, datetime

import pytest

from relay_api.domain.tasks import decode_cursor, encode_cursor
from relay_api.errors import ApiError


def test_cursor_roundtrip_keeps_microseconds_and_tz() -> None:
    at = datetime(2026, 12, 23, 10, 30, 15, 123456, tzinfo=UTC)
    tid = uuid.uuid4()
    assert decode_cursor(encode_cursor(at, tid)) == (at, tid)


@pytest.mark.parametrize("bad", ["!!", "", "bm90LWEtY3Vyc29y", "MjAyNnwxMjM"])
def test_bad_cursor_is_422(bad: str) -> None:
    with pytest.raises(ApiError) as e:
        decode_cursor(bad)
    assert e.value.status == 422
