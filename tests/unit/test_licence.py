"""RELAY is under Apache-2.0, and says whose work it builds on."""

import hashlib
import json
import tomllib
from pathlib import Path

import pytest

from tests.unit.test_dependency_register import register

REPO = Path(__file__).resolve().parents[2]
APACHE_2_0 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"


def test_the_licence_is_the_unchanged_apache_text() -> None:
    assert hashlib.sha256((REPO / "LICENSE").read_bytes()).hexdigest() == APACHE_2_0


@pytest.mark.parametrize(
    "project", ["pyproject.toml", "services/api/pyproject.toml", "services/worker/pyproject.toml"]
)
def test_every_python_project_declares_it(project: str) -> None:
    declared = tomllib.loads((REPO / project).read_text(encoding="utf-8"))["project"]
    assert declared["license"] == "Apache-2.0"


def test_the_web_app_declares_it() -> None:
    web = REPO / "apps" / "web"
    assert json.loads((web / "package.json").read_text(encoding="utf-8"))["license"] == "Apache-2.0"
    lock = json.loads((web / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["packages"][""]["license"] == "Apache-2.0"


def test_the_notices_name_every_package_that_ships() -> None:
    notices = (REPO / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
    shipped = {f"{p.name} {p.version}" for p in register.shipped()}
    named = set(notices.partition("PACKAGES\n")[2].partition("\nLICENCE TEXTS\n")[0].splitlines())
    named = {" ".join(line.split()[:2]) for line in named if line}
    assert named == shipped, "run: uv run python scripts/dependencies.py (after npm ci)"
