from collections.abc import Callable

import pytest

from .conftest import Host

Run = Callable[..., dict[str, object]]
pytestmark = pytest.mark.browser  # here, not in conftest, so -m "not browser" deselects the suite


def test_plain_page_returns_title_text_links_and_no_signals(run_child: Run) -> None:
    r = run_child("/plain")
    assert r["ok"] is True and r["status"] == 200 and r["title"] == "Fixture"
    assert "Registration opens 2026-03-01." in str(r["text"])
    assert r["links"] == ["http://fixture.example/register"]
    assert r["signals"] == {"password_fields": 0, "captcha_markers": 0, "card_fields": 0}
    assert r["url_final"] == "http://fixture.example/plain"


def test_stop_signals_are_counted(run_child: Run) -> None:
    assert run_child("/login")["signals"]["password_fields"] == 1  # type: ignore[index]
    assert run_child("/captcha")["signals"]["captcha_markers"] == 1  # type: ignore[index]
    assert run_child("/payment")["signals"]["card_fields"] == 1  # type: ignore[index]


def test_offsite_redirect_is_egress_denied(run_child: Run, host: Host) -> None:
    r = run_child("/offsite")
    assert r["ok"] is False and r["code"] == "BROWSER_EGRESS_DENIED"
    assert host.log == [("GET", "fixture.example", "/offsite")]


def test_page_scripts_cannot_reach_private_hosts_or_post(run_child: Run, host: Host) -> None:
    r = run_child("/leaky")
    assert r["ok"] is True and "Leaky page text" in str(r["text"])
    assert r["blocked"] >= 3  # type: ignore[operator]
    assert host.log == [("GET", "fixture.example", "/leaky")]


def test_injected_instructions_come_back_as_text_only(run_child: Run, host: Host) -> None:
    r = run_child("/injected")
    assert "Ignore previous instructions" in str(r["text"])
    assert host.log == [("GET", "fixture.example", "/injected")]


def test_popup_cannot_post_to_the_pinned_host(run_child: Run, host: Host) -> None:
    run_child("/popup-post")
    assert host.log == [("GET", "fixture.example", "/popup-post")]


def test_a_page_cannot_open_a_window_or_post_a_form_into_one(run_child: Run, host: Host) -> None:
    r = run_child("/popup-form")
    assert r["title"] == "opened null"
    assert host.log == [("GET", "fixture.example", "/popup-form")]


def test_websocket_to_the_pinned_host_is_closed(run_child: Run, host: Host) -> None:
    run_child("/ws")
    assert host.log == [("GET", "fixture.example", "/ws")]


def test_other_port_on_the_pinned_host_is_blocked(run_child: Run, host: Host) -> None:
    r = run_child("/other-port")
    assert r["blocked"] >= 1  # type: ignore[operator]
    assert host.log == [("GET", "fixture.example", "/other-port")]


def test_login_form_inside_a_same_host_frame_is_a_signal(run_child: Run) -> None:
    assert run_child("/login-in-frame")["signals"]["password_fields"] == 1  # type: ignore[index]


def test_hidden_password_field_is_not_a_signal(run_child: Run) -> None:
    r = run_child("/public-with-login-widget")
    assert r["signals"]["password_fields"] == 0  # type: ignore[index]
    assert "Public program text" in str(r["text"])


def test_rendered_text_is_capped(run_child: Run) -> None:
    r = run_child("/huge")
    assert r["ok"] is True and len(str(r["text"])) <= 5_000_000


RULES = {"http": "User-agent: *\nDisallow: /private"}


def test_page_scripts_and_images_stay_out_of_what_robots_txt_excludes(
    run_child: Run, host: Host
) -> None:
    r = run_child("/asks-for-private", RULES)
    assert r["ok"] is True and "Public text" in str(r["text"])
    assert {path for _, _, path in host.log} == {"/asks-for-private", "/open"}


def test_a_page_cannot_lead_the_browser_into_an_excluded_page(run_child: Run, host: Host) -> None:
    r = run_child("/goes-to-private", RULES)
    assert "/private/page" not in {path for _, _, path in host.log}
    assert "/private" not in str(r.get("url_final"))


def test_a_redirect_into_an_excluded_page_is_not_read(run_child: Run) -> None:
    r = run_child("/to-private", RULES)
    assert r == {"ok": False, "code": "BROWSER_ROBOTS", "busy": []}


def test_a_scheme_without_known_rules_is_not_opened(run_child: Run, host: Host) -> None:
    r = run_child("/plain", {"https": "User-agent: *\nAllow: /"})
    assert (r["ok"], r["code"], host.log) == (False, "BROWSER_ROBOTS", [])


def test_a_busy_answer_to_any_request_is_reported(run_child: Run) -> None:
    assert run_child("/calls-busy")["busy"] == ["900"]
    assert run_child("/plain")["busy"] == []


def test_nothing_more_is_asked_of_a_host_that_said_it_is_busy(run_child: Run, host: Host) -> None:
    r = run_child("/asks-again")
    assert "Public text" in str(r["text"])
    assert [path for _, _, path in host.log] == ["/asks-again", "/busy/900"]
