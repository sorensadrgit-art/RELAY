from pathlib import Path

import pytest
from pydantic import ValidationError

from relay_worker.providers.model import Intent, MalformedOutput, MockModelProvider

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "model"


def test_intent_requires_success_predicate_nonempty() -> None:
    with pytest.raises(ValidationError):
        Intent(task_type="FIND", success_predicate=[])
    ok = Intent(task_type="FIND", success_predicate=["name"])
    assert ok.constraints == {} and ok.allowed_origins == [] and ok.clarification is None


async def test_mock_provider_routes_by_match_then_hash() -> None:
    model = MockModelProvider(FIXTURES)
    program = await model.propose_intent("Find a kids swim program registration", {}, {})
    assert isinstance(program, Intent)
    assert program.success_predicate[0] == "program_name"

    hours = await model.propose_intent("When is the library open?", {}, {})
    assert isinstance(hours, Intent) and "opening_hours" in hours.success_predicate

    first = await model.propose_intent("Something nobody matched", {}, {})
    again = await model.propose_intent("Something nobody matched", {}, {})
    assert first == again  # deterministic fallback


async def test_mock_provider_malformed_fixture() -> None:
    out = await MockModelProvider(FIXTURES).propose_intent("[malformed] anything", {}, {})
    assert isinstance(out, MalformedOutput)
    assert out.raw.startswith("Sure!")


async def test_answers_resolve_clarification() -> None:
    model = MockModelProvider(FIXTURES)
    asked = await model.propose_intent("Find a pool near me", {}, {})
    assert isinstance(asked, Intent) and asked.clarification is not None
    answered = await model.propose_intent("Find a pool near me", {}, {"1": "Philadelphia"})
    assert isinstance(answered, Intent) and answered.clarification is None
    assert answered.constraints["answer_1"] == "Philadelphia"
