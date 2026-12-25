"""What CI and the images download is fixed to one version: a tag can be moved to other code."""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = {p.name: p.read_text(encoding="utf-8") for p in (REPO / ".github/workflows").iterdir()}
STAGING = {p.name: p.read_text(encoding="utf-8") for p in (REPO / "deploy/staging").iterdir()}


def _found(pattern: str, files: dict[str, str]) -> list[tuple[str, str]]:
    return [(name, hit) for name, text in files.items() for hit in re.findall(pattern, text, re.M)]


def test_every_action_is_pinned_to_a_commit_and_names_its_version() -> None:
    uses = _found(r"^\s*(?:- )?uses:\s*(.+)$", WORKFLOWS)
    assert len(uses) > 20
    loose = [u for u in uses if not re.fullmatch(r"[\w./-]+@[0-9a-f]{40} # v\d[\w.]*", u[1])]
    assert not loose


def test_an_action_has_the_same_commit_everywhere() -> None:
    pins: dict[str, set[str]] = {}
    for _, use in _found(r"uses:\s*(.+)$", WORKFLOWS):
        name, _, pin = use.partition("@")
        pins.setdefault(name, set()).add(pin)
    assert {name: found for name, found in pins.items() if len(found) > 1} == {}


def test_every_image_is_pinned_to_a_digest() -> None:
    images = _found(r"^\s*(?:image:|FROM)\s+(\S+)", WORKFLOWS | STAGING)
    assert len(images) >= 6
    assert not [i for i in images if not re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", i[1])]
    # Tests, live benchmark and staging run on the same Postgres.
    assert len({image for _, image in images if image.startswith("postgres:")}) == 1


def test_downloaded_tools_have_a_version() -> None:
    tools = _found(r"\buvx\s+(\S+)", WORKFLOWS)
    assert tools and all(re.fullmatch(r"[\w-]+@\d+(?:\.\d+)+", tool) for _, tool in tools)
    for name, text in WORKFLOWS.items():
        steps = [s for s in re.split(r"\n      - ", text) if "astral-sh/setup-uv@" in s]
        assert steps and all(re.search(r'^\s+version: "\d+\.\d+\.\d+"$', s, re.M) for s in steps), (
            name
        )
