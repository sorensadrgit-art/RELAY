"""Task state machine (spec §4). The only legal way to change a task's state is
transition(); every writer (API and worker) goes through it."""

from enum import StrEnum


class TaskState(StrEnum):
    RECEIVED = "RECEIVED"
    NEEDS_INPUT = "NEEDS_INPUT"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    VERIFYING = "VERIFYING"
    VERIFIED = "VERIFIED"
    PARTIAL = "PARTIAL"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"


S = TaskState

TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    S.RECEIVED: frozenset({S.NEEDS_INPUT, S.QUEUED, S.BLOCKED, S.FAILED}),
    S.NEEDS_INPUT: frozenset({S.QUEUED, S.CANCEL_REQUESTED, S.FAILED}),
    S.QUEUED: frozenset({S.RUNNING, S.CANCEL_REQUESTED, S.FAILED}),
    S.RUNNING: frozenset({S.VERIFYING, S.NEEDS_INPUT, S.BLOCKED, S.FAILED, S.CANCEL_REQUESTED}),
    S.VERIFYING: frozenset({S.VERIFIED, S.PARTIAL, S.BLOCKED, S.FAILED, S.CANCEL_REQUESTED}),
    S.CANCEL_REQUESTED: frozenset({S.CANCELLED, S.OUTCOME_UNKNOWN}),
    S.VERIFIED: frozenset(),
    S.PARTIAL: frozenset(),
    S.BLOCKED: frozenset(),
    S.FAILED: frozenset(),
    S.CANCELLED: frozenset(),
    S.OUTCOME_UNKNOWN: frozenset(),
}

TERMINAL_STATES: frozenset[TaskState] = frozenset(s for s, out in TRANSITIONS.items() if not out)
LIVE_STATES: frozenset[TaskState] = frozenset(TaskState) - TERMINAL_STATES
CANCELLABLE_STATES: frozenset[TaskState] = frozenset(
    s for s, out in TRANSITIONS.items() if S.CANCEL_REQUESTED in out
)


class IllegalTransition(Exception):
    def __init__(self, current: TaskState, target: TaskState) -> None:
        super().__init__(f"illegal transition {current.value} -> {target.value}")
        self.current = current
        self.target = target


def transition(current: TaskState, target: TaskState) -> TaskState:
    if target not in TRANSITIONS[current]:
        raise IllegalTransition(current, target)
    return target
