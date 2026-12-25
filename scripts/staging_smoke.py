"""Smoke test for a running staging stack (CI `staging` job, or a host after bring-up).

  staging_smoke.py http --url http://127.0.0.1:8000     token in RELAY_SMOKE_TOKEN
  staging_smoke.py logs staging.log
  staging_smoke.py finished|queued|recovered state.json     recovery rehearsal, same token

`http`: health, create a task, poll it to a terminal state, read its events and receipt,
then create a second task and cancel it. `logs`: fail if the objective or the fixture
page's facts reached a log line. The rehearsal: `finished` runs a task and keeps its receipt,
`queued` leaves one waiting (stop the worker first), `recovered` checks after a crash or a
restore that the receipt is the same and the waiting task ends the same way. Exit 0 only when every
check holds."""

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx

from relay_api.domain.states import TERMINAL_STATES

OBJECTIVE = "Find the summer soccer program for my 8 year old in Philadelphia"
# What must never appear in api or worker logs: the request text and the page's facts.
NEEDLES = ("summer soccer program", "Summer Soccer Skills Camp", "Fairmount Park")
REHEARSAL = ("finished", "queued", "recovered")


def leaks(log_text: str, needles: tuple[str, ...] = NEEDLES) -> list[str]:
    lowered = tuple(n.lower() for n in needles)
    return [line for line in log_text.splitlines() if any(n in line.lower() for n in lowered)]


def _check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        raise SystemExit(1)


def _client(url: str, token: str) -> httpx.Client:
    return httpx.Client(base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=10)


def _create(c: httpx.Client) -> str:
    r = c.post(
        "/v1/tasks",
        json={"objective": OBJECTIVE},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    _check(r.status_code == 202, f"create task -> {r.status_code}")
    return str(r.json()["id"])


def _finish(c: httpx.Client, task_id: str, deadline_s: float) -> str:
    end = time.monotonic() + deadline_s
    while True:
        state = str(c.get(f"/v1/tasks/{task_id}").json().get("state"))
        if state in TERMINAL_STATES or time.monotonic() >= end:
            break
        time.sleep(1)
    _check(state in TERMINAL_STATES, f"task reached a terminal state ({state})")
    return state


def rehearse(c: httpx.Client, step: str, path: Path, deadline_s: float) -> None:
    if step == "finished":
        task_id = _create(c)
        _finish(c, task_id, deadline_s)
        receipt = c.get(f"/v1/tasks/{task_id}/receipt")
        _check(receipt.status_code == 200, "receipt readable")
        path.write_text(json.dumps({"finished": task_id, "receipt": receipt.json()}))
        return
    saved = json.loads(path.read_text())
    if step == "queued":
        task_id = _create(c)
        state = c.get(f"/v1/tasks/{task_id}").json()["state"]
        _check(state not in TERMINAL_STATES, f"task is waiting ({state})")
        path.write_text(json.dumps({**saved, "queued": task_id}))
        return
    receipt = c.get(f"/v1/tasks/{saved['finished']}/receipt")
    _check(receipt.status_code == 200, f"old receipt readable -> {receipt.status_code}")
    _check(receipt.json() == saved["receipt"], "old receipt unchanged")
    # Same request, so it must end as the one before the crash did, not merely end.
    state, before = _finish(c, saved["queued"], deadline_s), saved["receipt"]["status"]
    _check(state == before, f"waiting task ended as before the crash ({state}, was {before})")
    receipt = c.get(f"/v1/tasks/{saved['queued']}/receipt")
    _check(receipt.status_code == 200 and receipt.json()["status"] == state, "its receipt readable")


def http(url: str, token: str, deadline_s: int) -> None:
    with _client(url, token) as c:
        _check(c.get("/v1/health").status_code == 200, "health")
        task_id = _create(c)
        state = _finish(c, task_id, deadline_s)
        events = c.get(f"/v1/tasks/{task_id}/events").json()["items"]
        _check(len(events) >= 1, f"{len(events)} events recorded")
        if state in {"VERIFIED", "PARTIAL", "BLOCKED"}:
            rec = c.get(f"/v1/tasks/{task_id}/receipt")
            _check(rec.status_code == 200 and rec.json()["status"] == state, "receipt readable")
        cancel = c.post(f"/v1/tasks/{_create(c)}/cancellations")
        _check(
            cancel.status_code == 202
            and cancel.json()["state"] in {"CANCELLED", "CANCEL_REQUESTED"},
            f"cancel acknowledged ({cancel.json().get('state')})",
        )
        _check(
            c.get("/v1/tasks", headers={"Authorization": "Bearer nope"}).status_code == 401,
            "bad token is 401",
        )
    print(json.dumps({"task_id": task_id, "state": state, "events": len(events)}))


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("http", *REHEARSAL):
        h = sub.add_parser(name)
        if name in REHEARSAL:
            h.add_argument("path", type=Path)
        h.add_argument("--url", default="http://127.0.0.1:8000")
        h.add_argument("--deadline", type=int, default=120)
    lg = sub.add_parser("logs")
    lg.add_argument("path")
    args = ap.parse_args()
    if args.cmd != "logs":
        token = os.environ.get("RELAY_SMOKE_TOKEN")
        if not token:
            print("RELAY_SMOKE_TOKEN is required", file=sys.stderr)
            return 2
        if args.cmd == "http":
            http(args.url, token, args.deadline)
        else:
            with _client(args.url, token) as c:
                rehearse(c, args.cmd, args.path, args.deadline)
        return 0
    with open(args.path, encoding="utf-8", errors="replace") as f:
        bad = leaks(f.read())
    for line in bad[:10]:
        print("LEAK " + line[:160])
    _check(not bad, "no objective or page text in logs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
