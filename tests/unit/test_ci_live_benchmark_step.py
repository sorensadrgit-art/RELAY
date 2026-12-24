"""The live benchmark step in ci.yml: its report must survive a slow run and a failure."""

import os
import re
import subprocess
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _job() -> str:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    return ci.split("\n  providers-live:\n")[1].split("\n  tests-ok:\n")[0]


def _step(fragment: str) -> str:
    return next(s for s in _job().split("\n      - ")[1:] if fragment in s)


def _script(step: str) -> str:
    return textwrap.dedent(step.split("run: |\n")[1])


def _timeout(block: str) -> float:
    found = re.search(r"^\s+timeout-minutes: (\d+)$", block, re.M)
    assert found, "no timeout-minutes"
    return float(found[1])


def _run_step(tmp_path: Path, exit_code: int) -> subprocess.CompletedProcess[str]:
    """Run the step's script as the runner does (bash -e) with a stub `uv`."""
    uv = tmp_path / "uv"
    uv.write_text(f'#!/bin/sh\necho "$@" > "{tmp_path}/args"\nexit {exit_code}\n', encoding="utf-8")
    uv.chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}"}
    script = _script(_step("benchmark.py --live"))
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


def test_a_passing_benchmark_prints_no_error(tmp_path: Path) -> None:
    done = _run_step(tmp_path, 0)
    assert done.returncode == 0 and "::error" not in done.stdout


def test_time_limits_nest_so_the_report_is_uploaded_before_the_job_is_killed(
    tmp_path: Path,
) -> None:
    _run_step(tmp_path, 0)
    args = (tmp_path / "args").read_text(encoding="utf-8").split()
    budget = float(args[args.index("--max-minutes") + 1])
    assert float(args[args.index("--rpm") + 1]) > 0
    step, job = _timeout(_step("benchmark.py --live")), _timeout(_job())
    assert budget + 1.5 < step <= job - 3  # one 90 s case may start as the budget ends


def test_the_report_is_uploaded_whatever_happened_to_the_benchmark() -> None:
    assert "if: always()" in _step("upload-artifact")
