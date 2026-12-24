"""Benchmark scoring (spec §10). Deterministic: a case is correct when the receipt
status matches and every expected confirmed field has the expected normalized
value; a VERIFIED receipt the case did not expect is a false VERIFIED. No judge model."""

import re
import statistics
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from relay_worker.verification.verifier import Kind, kind_for, normalize

DISCLAIMER = (
    "Fixture benchmark; the held-out public set (30/25/25/20) needs a live model and "
    "public pages, not authorized."
)


@dataclass(frozen=True)
class Outcome:
    correct: bool
    false_verified: bool
    reason: str
    status: str = ""


def score(
    case: dict[str, Any], status: str, confirmed: dict[str, str], stop_code: str | None
) -> Outcome:
    expect = case["expect"]
    # Live cases list the statuses that are right when the facts match (the model picks
    # the success predicate, so VERIFIED and PARTIAL are both honest outcomes).
    allowed = [expect["status"]] if isinstance(expect["status"], str) else list(expect["status"])
    false_verified = status == "VERIFIED" and "VERIFIED" not in allowed
    if status not in allowed:
        why = f"status {status} != {'|'.join(allowed)}"
        if stop_code:
            why += f"; code {stop_code}"
        return Outcome(False, false_verified, why, status)
    if "stop_code" in expect and stop_code != expect["stop_code"]:
        return Outcome(False, False, f"stop_code {stop_code} != {expect['stop_code']}", status)
    wrong: list[str] = []
    missing: list[str] = []
    for field, want in expect.get("confirmed", {}).items():
        kind = kind_for(field)
        got = confirmed.get(field)
        # A live model names its own fields: a fact may sit under another name that
        # shares an identity word (adult_fee ~ adult_ticket_price), never under any name.
        candidates = [got] if got is not None else _same_identity(field, confirmed)
        if not candidates:
            missing.append(field)
        elif not any(_matches(c, want, kind) for c in candidates):
            wrong.append(f"{field}: {candidates[0]!r} != {want!r}")
    if wrong:
        # A VERIFIED receipt with a contradicting fact is the worst outcome.
        return Outcome(
            False,
            status == "VERIFIED",
            "; ".join(wrong + [f"{m}: missing" for m in missing]),
            status,
        )
    if missing:
        return Outcome(False, False, "missing: " + ", ".join(missing), status)
    return Outcome(True, False, "ok", status)


_KIND_WORDS = frozenset("fee price cost url link phone date deadline period".split())
_NEGATION = re.compile(r"\b(not|no|never|closed|except)\b|n't")


def _identity(field: str) -> set[str]:
    return set(field.lower().split("_")) - _KIND_WORDS


def _same_identity(field: str, confirmed: dict[str, str]) -> list[str]:
    ident = _identity(field)
    return [v for k, v in confirmed.items() if not ident or ident & _identity(k)]


def _matches(got: str, want: str, kind: Kind) -> bool:
    g, w = normalize(got, kind), normalize(want, kind)
    if not g or kind != "text" or g == w:
        return bool(g) and g == w
    # shortcut: a multi-word expected phrase inside un-negated model text counts; upgrade to
    # per-case accepted formulations once the live set shows real phrasings.
    return len(w.split()) > 1 and w in g and not _NEGATION.search(g)


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p * (len(ordered) - 1)))]


def summarize(
    by_type: dict[str, list[Outcome]],
    latencies_s: list[float],
    cost_cents: int,
    *,
    providers: str = "mock model, fixture search",
    target: dict[str, int] | None = None,
    note: str = DISCLAIMER,
) -> str:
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
        f"cost reserved: {cost_cents} cents ({providers})",
    ]
    if statuses := Counter(o.status for o in total if o.status):
        lines.append("statuses: " + ", ".join(f"{k} {v}" for k, v in sorted(statuses.items())))
    if target:
        per_type = ", ".join(f"{t} {len(by_type.get(t, []))}/{n}" for t, n in target.items())
        lines.append(f"set: {len(total)} of {sum(target.values())} target cases ({per_type})")
    lines += ["", note]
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
