"""Plan 1 latency gates, measured against a running API + worker (fixture web mode).
Prints a markdown table. Env: RELAY_API_URL (default http://localhost:8000), E2E_TOKEN.

Gates (spec §7): progress event <= 2 s; stop ack <= 2 s; p50 simple task <= 15 s."""

import os
import statistics
import sys
import time
import uuid

import httpx

API = os.environ.get("RELAY_API_URL", "http://localhost:8000")
TOKEN = os.environ["E2E_TOKEN"]
OBJECTIVE = "Find the summer soccer program for my 8 year old in Philadelphia"
TERMINAL = {"task.verified", "task.partial", "task.blocked", "task.failed", "task.cancelled"}
PRELUDE = {"task.received", "task.queued"}  # written by the API at creation, not progress


def create(c: httpx.Client) -> str:
    r = c.post(
        "/v1/tasks",
        json={"objective": OBJECTIVE, "context_url": "https://fixture.example/"},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    r.raise_for_status()
    return str(r.json()["id"])


def watch(c: httpx.Client, tid: str, t0: float) -> tuple[float, float, str]:
    """Poll events; return (first progress latency, terminal latency, terminal type)."""
    after, first = 0, None
    while True:
        items = c.get(f"/v1/tasks/{tid}/events", params={"after": after}).json()["items"]
        for e in items:
            after = e["seq"]
            if first is None and e["type"] not in PRELUDE:
                first = time.perf_counter() - t0
            if e["type"] in TERMINAL:
                assert first is not None
                return first, time.perf_counter() - t0, e["type"]
        time.sleep(0.05)


def main() -> int:
    runs = int(os.environ.get("MEASURE_RUNS", "20"))
    with httpx.Client(base_url=API, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=30) as c:
        firsts, totals, kinds = [], [], []
        for _ in range(runs):  # sequential: one active task per owner
            t0 = time.perf_counter()
            tid = create(c)
            first, total, kind = watch(c, tid, t0)
            firsts.append(first), totals.append(total), kinds.append(kind)
        # Stop ack: cancel right after creation, measure the round trip of the ack.
        acks = []
        for _ in range(5):
            tid = create(c)
            t0 = time.perf_counter()
            r = c.post(f"/v1/tasks/{tid}/cancellations")
            r.raise_for_status()
            acks.append(time.perf_counter() - t0)
            watch(c, tid, t0)  # wait until cancelled so the next run can start
    p50 = statistics.median(totals)
    rows = [
        ("first progress event (max over runs)", max(firsts), 2.0),
        ("stop ack round trip (max over 5)", max(acks), 2.0),
        ("fixture FIND task p50", p50, 15.0),
        ("fixture FIND task p95", sorted(totals)[int(0.95 * (len(totals) - 1))], 60.0),
    ]
    print(f"| measure ({runs} runs; outcomes: {sorted(set(kinds))}) | seconds | gate | ok |")
    print("|---|---|---|---|")
    ok = True
    for name, value, gate in rows:
        passed = value <= gate
        ok &= passed
        print(f"| {name} | {value:.3f} | <= {gate:g} | {'yes' if passed else 'NO'} |")
    return 0 if ok and set(kinds) == {"task.partial"} else 1


if __name__ == "__main__":
    sys.exit(main())
