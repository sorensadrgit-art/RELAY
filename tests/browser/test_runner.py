from collections.abc import Callable

from .conftest import Host

Run = Callable[[str], dict[str, object]]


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
