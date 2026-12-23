import pytest

from relay_api.domain.states import (
    LIVE_STATES,
    TERMINAL_STATES,
    TRANSITIONS,
    IllegalTransition,
    TaskState,
    transition,
)

EXPECTED_STATES = {
    "RECEIVED",
    "NEEDS_INPUT",
    "QUEUED",
    "RUNNING",
    "VERIFYING",
    "VERIFIED",
    "PARTIAL",
    "BLOCKED",
    "FAILED",
    "CANCEL_REQUESTED",
    "CANCELLED",
    "OUTCOME_UNKNOWN",
}


def test_exactly_the_twelve_spec_states_exist() -> None:
    assert {s.value for s in TaskState} == EXPECTED_STATES
    assert set(TRANSITIONS) == set(TaskState)


def test_every_terminal_state_has_no_outgoing() -> None:
    assert TERMINAL_STATES == frozenset(
        {
            TaskState.VERIFIED,
            TaskState.PARTIAL,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.CANCELLED,
            TaskState.OUTCOME_UNKNOWN,
        }
    )
    for state in TERMINAL_STATES:
        assert TRANSITIONS[state] == frozenset()


def test_illegal_transition_raises() -> None:
    with pytest.raises(IllegalTransition) as exc:
        transition(TaskState.VERIFIED, TaskState.RUNNING)
    assert "VERIFIED" in str(exc.value) and "RUNNING" in str(exc.value)


@pytest.mark.parametrize(
    "state", [TaskState.NEEDS_INPUT, TaskState.QUEUED, TaskState.RUNNING, TaskState.VERIFYING]
)
def test_cancel_allowed_from_each_live_state(state: TaskState) -> None:
    assert transition(state, TaskState.CANCEL_REQUESTED) is TaskState.CANCEL_REQUESTED


def test_live_states_are_the_cancellable_ones_plus_received_and_cancel_requested() -> None:
    assert LIVE_STATES == frozenset(
        {
            TaskState.RECEIVED,
            TaskState.NEEDS_INPUT,
            TaskState.QUEUED,
            TaskState.RUNNING,
            TaskState.VERIFYING,
            TaskState.CANCEL_REQUESTED,
        }
    )


def test_cancel_requested_only_resolves_to_cancelled_or_unknown() -> None:
    assert TRANSITIONS[TaskState.CANCEL_REQUESTED] == frozenset(
        {TaskState.CANCELLED, TaskState.OUTCOME_UNKNOWN}
    )
