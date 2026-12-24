"""Smoke test for a running staging stack (CI `staging` job, or a host after bring-up).

  staging_smoke.py http --url http://127.0.0.1:8000     token in RELAY_SMOKE_TOKEN
  staging_smoke.py logs staging.log

`http`: health, create a task, poll it to a terminal state, read its events and receipt,
then create a second task and cancel it. `logs`: fail if the objective or the fixture
page's facts reached a log line. Exit 0 only when every check holds."""

import argparse
import json
import os
import sys
import time
import uuid

import httpx

from relay_api.domain.states import TERMINAL_STATES

OBJECTIVE = "Find the summer soccer program for my 8 year old in Philadelphia"
# What must never appear in api or worker logs: the request text and the page's facts.
NEEDLES = ("summer soccer program", "Summer Soccer Skills Camp", "Fairmount Park")


def leaks(log_text: str, needles: tuple[str, ...] = NEEDLES) -> list[str]:
    lowered = tuple(n.lower() for n in needles)
    return [line for line in log_text.splitlines() if any(n in line.lower() for n in lowered)]


def _check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        raise SystemExit(1)


def http(url: str, token: str, deadline_s: int) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(base_url=url, headers=headers, timeout=10) as c:
        _check(c.get("/v1/health").status_code == 200, "health")
        r = c.post(
            "/v1/tasks",
            json={"objective": OBJECTIVE},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        _check(r.status_code == 202, f"create task -> {r.status_code}")
        task_id, state = r.json()["id"], r.json()["state"]
        end = time.monotonic() + deadline_s
        while state not in TERMINAL_STATES and time.monotonic() < end:
            time.sleep(1)
            state = c.get(f"/v1/tasks/{task_id}").json()["state"]
        _check(state in TERMINAL_STATES, f"task reached a terminal state ({state})")
        events = c.get(f"/v1/tasks/{task_id}/events").json()["items"]
        _check(len(events) >= 1, f"{len(events)} events recorded")
        if state in {"VERIFIED", "PARTIAL", "BLOCKED"}:
            rec = c.get(f"/v1/tasks/{task_id}/receipt")
            _check(rec.status_code == 200 and rec.json()["status"] == state, "receipt readable")
        r2 = c.post(
            "/v1/tasks",
            json={"objective": OBJECTIVE},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        _check(r2.status_code == 202, "second task created")
        cancel = c.post(f"/v1/tasks/{r2.json()['id']}/cancellations")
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
    h = sub.add_parser("http")
    h.add_argument("--url", default="http://127.0.0.1:8000")
    h.add_argument("--deadline", type=int, default=120)
    lg = sub.add_parser("logs")
    lg.add_argument("path")
    args = ap.parse_args()
    if args.cmd == "http":
        token = os.environ.get("RELAY_SMOKE_TOKEN")
        if not token:
            print("RELAY_SMOKE_TOKEN is required", file=sys.stderr)
            return 2
        http(args.url, token, args.deadline)
        return 0
    with open(args.path, encoding="utf-8", errors="replace") as f:
        bad = leaks(f.read())
    for line in bad[:10]:
        print("LEAK " + line[:160])
    _check(not bad, "no objective or page text in logs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
