import uuid
from datetime import UTC, datetime, timedelta

import pytest

from relay_api.settings import Settings
from relay_worker.policy import PolicyController, ToolRequest, Usage

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def req(tool: str = "safe_public_fetch", step: int = 1) -> ToolRequest:
    return ToolRequest(
        task_id=uuid.uuid4(), tool=tool, input={"url": "https://example.com"}, step=step
    )


def usage(actions: int = 0, cents: int = 0, deadline_in_s: int = 60) -> Usage:
    return Usage(
        tool_actions=actions,
        est_cost_cents=cents,
        deadline_at=NOW + timedelta(seconds=deadline_in_s),
    )


@pytest.fixture
def controller() -> PolicyController:
    return PolicyController(Settings(environment="test"))


def test_allows_a_normal_fetch(controller: PolicyController) -> None:
    assert controller.check(req(), usage(), NOW).allowed


def test_step_16_denied(controller: PolicyController) -> None:
    assert controller.check(req(step=15), usage(actions=14), NOW).allowed
    d = controller.check(req(step=16), usage(actions=15), NOW)
    assert (d.allowed, d.code) == (False, "POLICY_STEP_LIMIT")


def test_deadline_passed_denied(controller: PolicyController) -> None:
    d = controller.check(req(), usage(deadline_in_s=-1), NOW)
    assert d.code == "POLICY_DEADLINE"


def test_cost_cap_reached_denied(controller: PolicyController) -> None:
    assert controller.check(req(), usage(cents=9), NOW).allowed
    assert controller.check(req(), usage(cents=10), NOW).code == "POLICY_BUDGET"
    # a paid tool is denied as soon as its pessimistic reserve would cross the cap
    assert controller.check(req("public_search"), usage(cents=9), NOW).code == "POLICY_BUDGET"


def test_browser_denied_when_flag_false(controller: PolicyController) -> None:
    d = controller.check(req("browser_action"), usage(), NOW)
    assert d.code == "POLICY_TOOL_DISABLED"
    enabled = PolicyController(Settings(environment="test", browser_enabled=True))
    assert enabled.check(req("browser_action"), usage(), NOW).allowed


def test_unknown_tool_denied(controller: PolicyController) -> None:
    assert controller.check(req("shell_exec"), usage(), NOW).code == "POLICY_UNKNOWN_TOOL"


def test_browser_allowed_when_flag_on() -> None:
    controller = PolicyController(Settings(environment="test", browser_enabled=True))
    assert controller.check(req("browser_action"), usage(), NOW).allowed


def test_browser_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RELAY_BROWSER_EXECUTABLE", raising=False)
    s = Settings(environment="test")
    assert (s.browser_time_s, s.browser_min_text_chars, s.browser_executable) == (60, 200, None)
