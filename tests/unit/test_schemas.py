import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from relay_api.main import create_app
from relay_api.schemas import ErrorResponse, TaskCreate

REPO = Path(__file__).resolve().parents[2]


def test_task_create_rejects_owner_field() -> None:
    with pytest.raises(ValidationError) as exc:
        TaskCreate.model_validate(
            {"objective": "x", "owner_id": "11111111-1111-1111-1111-111111111111"}
        )
    assert exc.value.errors()[0]["type"] == "extra_forbidden"


@pytest.mark.parametrize("length,ok", [(0, False), (1, True), (2000, True), (2001, False)])
def test_objective_length_bounds(length: int, ok: bool) -> None:
    payload = {"objective": "a" * length}
    if ok:
        assert TaskCreate.model_validate(payload).objective == "a" * length
    else:
        with pytest.raises(ValidationError):
            TaskCreate.model_validate(payload)


def test_task_create_rejects_non_http_context_url() -> None:
    with pytest.raises(ValidationError):
        TaskCreate.model_validate({"objective": "x", "context_url": "ftp://example.com/a"})


def test_error_response_shape() -> None:
    err = ErrorResponse(code="NOT_FOUND", message="no", requestId="r1")
    assert err.model_dump() == {
        "code": "NOT_FOUND",
        "message": "no",
        "requestId": "r1",
        "details": {},
    }


def test_openapi_export_matches_checked_in_contract() -> None:
    checked_in = json.loads((REPO / "packages/contracts/openapi.json").read_text(encoding="utf-8"))
    assert create_app().openapi() == checked_in, "run: uv run python scripts/export_openapi.py"


def test_preferences_patch_explicit_null_is_ignored() -> None:
    # A PATCH with {"high_contrast": null} must not store null; the null value
    # is filtered out before merging, leaving the current boolean untouched.
    from relay_api.schemas import PreferencesPatch, PreferencesRead

    patch = PreferencesPatch.model_validate({"high_contrast": None, "large_text": True})
    dump = {k: v for k, v in patch.model_dump(exclude_unset=True).items() if v is not None}
    current = PreferencesRead()
    merged = current.model_copy(update=dump)
    assert merged.high_contrast is False  # kept the default, not None
    assert merged.large_text is True
