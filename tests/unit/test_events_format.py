from datetime import UTC, datetime

from relay_api.domain.events import TERMINAL_EVENT_TYPES, format_sse
from relay_api.schemas import TaskEventRead


def test_sse_frame_has_id_event_and_json_data() -> None:
    ev = TaskEventRead(
        seq=7, type="task.running", at=datetime(2026, 1, 1, tzinfo=UTC), payload={"a": 1}
    )
    frame = format_sse(ev)
    assert frame.startswith("id: 7\nevent: task.running\ndata: {")
    assert frame.endswith("}\n\n")
    assert '"payload":{"a":1}' in frame


def test_terminal_event_types_match_terminal_states() -> None:
    assert TERMINAL_EVENT_TYPES == {
        "task.verified",
        "task.partial",
        "task.blocked",
        "task.failed",
        "task.cancelled",
        "task.outcome_unknown",
    }
