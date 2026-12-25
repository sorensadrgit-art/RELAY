import importlib.util
import json
from pathlib import Path

import httpx
import pytest

spec = importlib.util.spec_from_file_location(
    "staging_smoke", Path(__file__).resolve().parents[2] / "scripts" / "staging_smoke.py"
)
assert spec and spec.loader
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


def test_leaks_finds_objective_and_page_facts_case_insensitively() -> None:
    log = "\n".join(
        [
            "api trace=abc POST /v1/tasks 202",
            "worker trace=abc objective=find the SUMMER SOCCER PROGRAM for my kid",
            "worker trace=abc claim excerpt 'Fairmount Park, Field 3'",
            "worker trace=abc task.blocked NO_CANDIDATES",
        ]
    )
    bad = smoke.leaks(log)
    assert len(bad) == 2 and all("trace=abc" in line for line in bad)
    assert smoke.leaks("api trace=x GET /v1/health 200") == []


def _server(receipt: dict[str, str], state: str) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(202, json={"id": "t2", "state": state})
        if request.url.path.endswith("/receipt"):
            return httpx.Response(200, json=receipt)
        return httpx.Response(200, json={"state": state})

    return httpx.Client(base_url="http://relay", transport=httpx.MockTransport(answer))


def test_recovery_needs_the_same_receipt_and_the_waiting_task_done(tmp_path: Path) -> None:
    saved, kept = tmp_path / "state.json", {"status": "VERIFIED"}
    smoke.rehearse(_server(kept, "VERIFIED"), "finished", saved, 0)
    smoke.rehearse(_server(kept, "QUEUED"), "queued", saved, 0)
    smoke.rehearse(_server(kept, "VERIFIED"), "recovered", saved, 0)
    with pytest.raises(SystemExit):  # the receipt changed
        smoke.rehearse(_server({"status": "PARTIAL"}, "VERIFIED"), "recovered", saved, 0)
    with pytest.raises(SystemExit):  # the waiting task never ran
        smoke.rehearse(_server(kept, "QUEUED"), "recovered", saved, 0)


def test_a_waiting_task_that_fails_after_recovery_does_not_pass(tmp_path: Path) -> None:
    saved, kept = tmp_path / "state.json", {"status": "BLOCKED"}
    saved.write_text(json.dumps({"finished": "t1", "receipt": kept, "queued": "t2"}))
    smoke.rehearse(_server(kept, "BLOCKED"), "recovered", saved, 0)
    for state in ("FAILED", "CANCELLED", "PARTIAL"):
        with pytest.raises(SystemExit):
            smoke.rehearse(_server(kept, state), "recovered", saved, 0)


def test_a_task_that_already_ran_does_not_count_as_waiting(tmp_path: Path) -> None:
    saved = tmp_path / "state.json"
    saved.write_text("{}")
    with pytest.raises(SystemExit):
        smoke.rehearse(_server({}, "VERIFIED"), "queued", saved, 0)
