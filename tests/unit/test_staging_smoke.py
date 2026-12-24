import importlib.util
from pathlib import Path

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
