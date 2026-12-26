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


def _package(name: str, version: str) -> register.Package:
    return next(p for p in register.shipped() if (p.name, p.version) == (name, version))


@pytest.mark.parametrize(("name", "inside"), [("postcss", "next"), ("semver", "sharp")])
def test_a_package_below_another_one_gets_its_own_licence_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, inside: str
) -> None:
    lock = json.loads((REPO / "apps/web/package-lock.json").read_text(encoding="utf-8"))
    nested = f"{inside}/node_modules/{name}"
    version = lock["packages"][f"node_modules/{nested}"]["version"]
    for where in (name, nested):  # the first is another version, for development only
        (tmp_path / where).mkdir(parents=True)
        (tmp_path / where / "LICENSE").write_text(where)
    monkeypatch.setattr(register, "MODULES", tmp_path)
    assert register._licence_files(_package(name, version)) == [tmp_path / nested / "LICENSE"]


def test_licences_kept_beside_bundled_code_are_found(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "next"
    texts = ["LICENSE", "lib/a.js.LICENSE", "lib/b.js.LICENSE.txt", "lib/THIRD-PARTY-NOTICES.txt"]
    texts += ["CopyrightNotice.txt", "licenses/AUTHORS.rst"]
    code = ["lib/license.js", "lib/a.js", "lib/visibility-notice.d.ts", "lib/licensed.css"]
    for name in [*texts, *code]:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(name)
    monkeypatch.setattr(register, "MODULES", tmp_path)
    found = register._licence_files(next(p for p in register.shipped() if p.name == "next"))
    assert {str(f.relative_to(root)) for f in found} == set(texts)


def test_the_notices_carry_what_playwright_bundles() -> None:
    notices = (REPO / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
    texts = notices.partition("\nLICENCE TEXTS\n")[2]
    assert "utilsBundle.js.LICENSE" in texts  # the pointer
    assert "THIRD-PARTY SOFTWARE" in texts.upper() and "https-proxy-agent" in texts  # the texts
