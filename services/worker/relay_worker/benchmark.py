"""Benchmark scoring (spec §10). Deterministic: a case is correct when the receipt
status matches and every expected confirmed field has the expected normalized
value; a VERIFIED receipt the case did not expect is a false VERIFIED. No judge model."""

import re
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from relay_worker.verification.verifier import kind_for, normalize

DISCLAIMER = (
    "Fixture benchmark; the held-out public set (30/25/25/20) needs a live model and "
    "public pages, not authorized."
)


@dataclass(frozen=True)
class Outcome:
    correct: bool
    false_verified: bool
    reason: str


def score(
    case: dict[str, Any], status: str, confirmed: dict[str, str], stop_code: str | None
) -> Outcome:
    expect = case["expect"]
    false_verified = status == "VERIFIED" and expect["status"] != "VERIFIED"
    if status != expect["status"]:
        return Outcome(False, false_verified, f"status {status} != {expect['status']}")
    if "stop_code" in expect and stop_code != expect["stop_code"]:
        return Outcome(False, False, f"stop_code {stop_code} != {expect['stop_code']}")
    for field, want in expect.get("confirmed", {}).items():
        kind = kind_for(field)
        got = confirmed.get(field)
        if got is None or normalize(got, kind) != normalize(want, kind):
            # A VERIFIED receipt with the wrong fact is the worst outcome, not a near miss.
            return Outcome(False, status == "VERIFIED", f"{field}: {got!r} != {want!r}")
    return Outcome(True, False, "ok")


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p * (len(ordered) - 1)))]


def summarize(by_type: dict[str, list[Outcome]], latencies_s: list[float], cost_cents: int) -> str:
    lines = ["| type | n | correct | incorrect | false VERIFIED |", "|---|---|---|---|---|"]
    total = [o for outs in by_type.values() for o in outs]
    for name, outs in [*sorted(by_type.items()), ("total", total)]:
        ok = sum(o.correct for o in outs)
        fv = sum(o.false_verified for o in outs)
        lines.append(f"| {name} | {len(outs)} | {ok} | {len(outs) - ok} | {fv} |")
    lines += [
        "",
        f"false VERIFIED: {sum(o.false_verified for o in total)} (gate: 0)",
        f"latency p50 {statistics.median(latencies_s) if latencies_s else 0:.2f} s, "
        f"p95 {_pct(latencies_s, 0.95):.2f} s over {len(latencies_s)} runs",
        f"cost reserved: {cost_cents} cents (mock model, fixture search)",
        "",
        DISCLAIMER,
    ]
    return "\n".join(lines) + "\n"


def check_inventory(entries: list[dict[str, str]], repo: Path) -> list[str]:
    """Adversarial entries whose pytest node id names no live test function in that file;
    a skipped or xfail-marked function does not count as cover."""
    missing = []
    for e in entries:
        path, _, name = e["test"].partition("::")
        file = repo / path
        found = (
            re.search(
                rf"((?:^\s*@.*\n)*)^(async )?def {re.escape(name)}\(",
                file.read_text(encoding="utf-8"),
                re.M,
            )
            if file.is_file()
            else None
        )
        if found is None or re.search(r"mark\.(skip|xfail)", found.group(1)):
            missing.append(f"{e['id']}: {e['test']}")
    return missing
