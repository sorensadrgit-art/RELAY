"""The live benchmark workflow: only a person starts it, and its report must survive a slow
run and a failure."""

import os
import re
import subprocess
import textwrap
from pathlib import Path

from relay_worker.benchmark import LIVE_MINUTES, MAX_REQUESTS

REPO = Path(__file__).resolve().parents[2]


WORKFLOWS = REPO / ".github" / "workflows"


def _live() -> str:
    return (WORKFLOWS / "live.yml").read_text(encoding="utf-8")


def _job() -> str:
    return _live().split("\n  providers-live:\n")[1]


def _step(fragment: str) -> str:
    return next(s for s in _job().split("\n      - ")[1:] if fragment in s)


def _script(step: str) -> str:
    return textwrap.dedent(step.split("run: |\n")[1])


def _timeout(block: str) -> float:
    found = re.search(r"^\s+timeout-minutes: (\d+)$", block, re.M)
    assert found, "no timeout-minutes"
    return float(found[1])


def _run_step(
    tmp_path: Path, exit_code: int, rpm: str = "10", tpm: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run the step's script as the runner does (bash -e) with a stub `uv`."""
    uv = tmp_path / "uv"
    uv.write_text(f'#!/bin/sh\necho "$@" > "{tmp_path}/args"\nexit {exit_code}\n', encoding="utf-8")
    uv.chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "RPM": rpm, "TPM": tpm}
    script = _script(_step("benchmark.py --live --out"))
    return subprocess.run(  # noqa: S603 - our own workflow text and a stub
        ["bash", "-e", "-c", script],  # noqa: S607
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_failing_benchmark_still_prints_the_error_annotation(tmp_path: Path) -> None:
    done = _run_step(tmp_path, 1)
    assert "::error title=held-out benchmark::" in done.stdout
    assert done.returncode == 1


def test_an_unfinished_run_is_red_and_not_called_a_false_verified(tmp_path: Path) -> None:
    done = _run_step(tmp_path, 3)
    assert done.returncode == 3
    assert "no score" in done.stdout and "VERIFIED" not in done.stdout


def test_bad_inputs_and_missing_keys_are_found_before_anything_is_spent() -> None:
    job = _job()
    check = _step("--check")
    assert job.index("--check") < job.index("provider_smoke.py")
    for needed in ("$RPM", "$TPM", "RELAY_MODEL_MAX_PAGE_CHARS", "RELAY_MODEL_PROVIDER: gemini"):
        assert needed in check, needed


def test_a_worst_case_run_fits_the_time_budget_at_the_default_rate(tmp_path: Path) -> None:
    _run_step(tmp_path, 0)
    args = (tmp_path / "args").read_text(encoding="utf-8").split()
    budget = float(args[args.index("--max-minutes") + 1])
    assert budget == LIVE_MINUTES and budget > MAX_REQUESTS / 10


def test_a_passing_benchmark_prints_no_error(tmp_path: Path) -> None:
    done = _run_step(tmp_path, 0)
    assert done.returncode == 0 and "::error" not in done.stdout


def test_time_limits_nest_so_the_report_is_uploaded_before_the_job_is_killed(
    tmp_path: Path,
) -> None:
    _run_step(tmp_path, 0)
    args = (tmp_path / "args").read_text(encoding="utf-8").split()
    budget = float(args[args.index("--max-minutes") + 1])
    assert args[args.index("--rpm") + 1] == "10"
    assert "--tpm" not in args  # unknown limit: not paced by tokens
    step, job = _timeout(_step("benchmark.py --live --out")), _timeout(_job())
    assert budget + 1.5 < step <= job - 3  # one 90 s case may start as the budget ends


def test_the_report_is_uploaded_whatever_happened_to_the_benchmark() -> None:
    assert "if: always()" in _step("upload-artifact")


def test_the_limits_given_at_the_start_reach_the_benchmark(tmp_path: Path) -> None:
    _run_step(tmp_path, 0, rpm="7", tpm="120000")
    args = (tmp_path / "args").read_text(encoding="utf-8").split()
    assert args[args.index("--rpm") + 1] == "7"
    assert args[args.index("--tpm") + 1] == "120000"


def test_only_a_person_can_start_a_live_run() -> None:
    """No push, pull request, merge or schedule may spend provider quota."""
    triggers = _live().split("\non:\n")[1].split("\n\n")[0]
    assert re.findall(r"^  (\w+):", triggers, re.M) == ["workflow_dispatch"]
    for path in WORKFLOWS.glob("*.yml"):
        if path.name != "live.yml":
            text = path.read_text(encoding="utf-8")
            assert "GEMINI_API_KEY" not in text and "TAVILY_API_KEY" not in text, path.name


def test_inputs_are_never_pasted_into_a_script() -> None:
    for step in _job().split("\n      - ")[1:]:
        if "run: " in step:
            assert "${{" not in step.split("run: ", 1)[1], step


def test_the_benchmark_does_not_start_when_the_smoke_fails() -> None:
    """A dead key fails the smoke: a hundred more failed calls would prove nothing."""
    job = _job()
    assert job.index("provider_smoke.py") < job.index("benchmark.py --live --out")
    assert "continue-on-error" not in job
