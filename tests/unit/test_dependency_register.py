"""docs/DEPENDENCIES.md lists what ships, from the lockfiles: it must not go stale, and a
licence outside the known permissive ones must be named for a person to look at."""

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("dependencies", REPO / "scripts" / "dependencies.py")
assert spec and spec.loader
register = importlib.util.module_from_spec(spec)
spec.loader.exec_module(register)


def test_the_register_matches_the_lockfiles() -> None:
    written = (REPO / "docs" / "DEPENDENCIES.md").read_text(encoding="utf-8")
    assert written == register.render(), "run: uv run python scripts/dependencies.py"


def test_every_locked_package_has_a_licence() -> None:
    rows = [*register.python_packages(), *register.web_packages()]
    assert len(rows) > 100
    assert [r for r in rows if not r.licence] == []


@pytest.mark.parametrize(
    ("licence", "look"),
    [
        ("MIT", False),
        ("Apache-2.0 OR BSD-3-Clause", False),
        ("MIT AND PSF-2.0", False),
        ("MPL-2.0", True),
        ("Apache-2.0 AND LGPL-3.0-or-later", True),
        ("GPL-3.0-only OR MIT", True),  # a choice someone has to make
        ("SEE LICENSE IN file", True),
        ("", True),
    ],
)
def test_anything_but_a_known_permissive_licence_is_for_a_person(licence: str, look: bool) -> None:
    assert register.needs_a_look(licence) is look
