"""Dependency register (docs/DEPENDENCIES.md): every package that ships, with its version, source
and declared licence, from the lockfiles and the installed package metadata. And the licence
texts those packages carry (THIRD_PARTY_NOTICES.txt), from the installed files.

  npm --prefix apps/web ci
  uv run python scripts/dependencies.py     # rewrite both after a dependency change

tests/unit/test_dependency_register.py and test_licence.py fail when a file is stale. The licences
are what the packages declare; nothing here is a legal judgement."""

import json
import re
import subprocess
from importlib import metadata
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "docs" / "DEPENDENCIES.md"
NOTICES = REPO / "THIRD_PARTY_NOTICES.txt"
MODULES = REPO / "apps" / "web" / "node_modules"
# LICENSE, license-mit.txt, ThirdPartyNotices.txt; and beside bundled code, bundle.js.LICENSE.txt
LICENCE_FILE = re.compile(
    r"(licen[cs]es?|copying|copyright.*|notices?|third.?party.*)([._-].*)?$"
    r"|.+\.(licen[cs]es?|notices?)(\.(txt|md))?$",
    re.I,
)
PERMISSIVE = {
    "0BSD",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CNRI-Python",
    "ISC",
    "MIT",
    "MIT-0",
    "PSF-2.0",
}
# What a package carries inside it under another licence than it declares, read from the installed
# files. A unit test scans the Python licence files for copyleft wording this list does not name.
BUNDLED = [
    ("lxml", "GNU libiconv in the built wheel: LGPL-2.1", "API and worker"),
    (
        "next",
        "`@vercel/og`: MPL-2.0; many smaller libraries, each with its LICENSE file",
        "web app",
    ),
    ("playwright", "a Node.js binary with its own list of licences", "worker (browser off)"),
]


class Package(NamedTuple):
    name: str
    version: str
    licence: str
    source: str


def needs_a_look(licence: str) -> bool:
    return not set(re.split(r" (?:AND|OR) ", licence.replace("(", "").replace(")", ""))) <= (
        PERMISSIVE
    )


def python_packages() -> list[Package]:
    export = (
        "uv export --frozen --all-packages --no-dev --no-emit-workspace --no-hashes --no-header"
    )
    locked = subprocess.run(
        [*export.split(), "--no-annotate"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout
    rows = []
    for name, version in re.findall(r"^([\w.-]+)(?:\[[^]]*\])?==([^ ;\n]+)", locked, re.M):
        about = metadata.metadata(name)
        licence = about.get("License-Expression") or about.get("License") or ""
        rows.append(
            Package(name, version, licence.strip(), f"https://pypi.org/project/{name}/{version}/")
        )
    return sorted(rows)


def _web_locked() -> dict[Package, list[str]]:
    """Each package with the places it is installed in: another version may sit elsewhere."""
    lock = json.loads((REPO / "apps/web/package-lock.json").read_text(encoding="utf-8"))
    places: dict[Package, list[str]] = {}
    for path, p in lock["packages"].items():
        if path and not p.get("dev"):
            name = path.rpartition("node_modules/")[2]
            source = f"https://www.npmjs.com/package/{name}/v/{p['version']}"
            package = Package(name, p["version"], p.get("license", ""), source)
            places.setdefault(package, []).append(path.removeprefix("node_modules/"))
    return places


def web_packages() -> list[Package]:
    return sorted(_web_locked())


def shipped() -> list[Package]:
    return [*python_packages(), *web_packages()]


def _licence_files(package: Package) -> list[Path]:
    if package.source.startswith("https://pypi.org/"):
        found = [Path(str(f.locate())) for f in metadata.files(package.name) or []]
    else:  # not installed: a build for another platform
        roots = [MODULES / place for place in _web_locked()[package]]
        found = [
            f
            for root in roots
            for f in root.rglob("*")
            if "node_modules" not in f.relative_to(root).parts
        ]
    code = {".py", ".pyc", ".js", ".mjs", ".cjs", ".ts", ".map", ".json", ".css"}
    return sorted(
        f
        for f in found
        if (LICENCE_FILE.match(f.name) or f.parent.name.lower() == "licenses")  # with AUTHORS
        and f.suffix not in code
        and f.is_file()
    )


def render_notices() -> str:
    """Each text once, with the packages that carry it."""
    if not MODULES.is_dir():
        raise SystemExit("apps/web/node_modules is missing: run npm --prefix apps/web ci")
    texts: dict[str, set[str]] = {}
    listed = []
    for p in shipped():
        files = _licence_files(p)
        for f in files:
            text = f.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").strip()
            texts.setdefault(text, set()).add(f"{p.name} {p.version}")
        listed.append(f"{p.name} {p.version}  {p.licence}  {p.source}{'' if files else '  [1]'}")
    rule = "=" * 78
    lines = [
        "Third-party software RELAY builds on",
        "",
        "Generated by scripts/dependencies.py from the installed packages; do not edit.",
        "RELAY's own licence is in LICENSE. No code of these packages is copied into the",
        "repository; they are installed from the lockfiles. Not covered: system packages in",
        "the container images, Node.js, and the browser builds Playwright downloads.",
        "",
        "[1] The package has no licence file, or is a build for another platform that was not",
        "installed here. Its declared licence and source are given.",
        "",
        "PACKAGES",
        *listed,
        "",
        "LICENCE TEXTS",
    ]
    for text, carriers in sorted(texts.items(), key=lambda t: (sorted(t[1]), t[0])):
        lines += [rule, *sorted(carriers), rule, "", text, ""]
    return "\n".join(line.rstrip() for line in "\n".join(lines).split("\n")) + "\n"


def _table(rows: list[Package]) -> list[str]:
    lines = ["| package | version | declared licence |", "|---|---|---|"]
    return lines + [f"| [{r.name}]({r.source}) | {r.version} | {r.licence} |" for r in rows]


def render() -> str:
    python, web = python_packages(), web_packages()
    look = [r for r in [*python, *web] if needs_a_look(r.licence)]
    lines = [
        "# Dependency register",
        "",
        "Generated by `uv run python scripts/dependencies.py`; do not edit. A unit test fails when",
        "it no longer matches the lockfiles. Licences are the ones the packages declare; this is",
        "not a legal review.",
        "",
        "| question | answer |",
        "|---|---|",
        "| provenance | `uv.lock` and `package-lock.json` carry a hash for every download |",
        "| known advisories | the `audit` job (`pip-audit`, all Python packages) and the `web` job "
        "(`npm audit`, runtime, high and above) on every CI run |",
        "| rollback | revert the lockfile change; both installs are frozen to the lockfile |",
        "| not covered | development tools, system packages in the container images, the Chromium "
        "and ffmpeg builds Playwright downloads, the Node.js that runs the web app, the terms of "
        "Gemini and Tavily |",
        "",
        f"## Licences for a person to look at ({len(look)})",
        "",
        "Every other package declares a permissive licence (MIT, BSD, Apache-2.0, ISC, PSF and",
        "alike). What some of them carry inside is in the next table.",
        "",
        *_table(look),
        "",
        f"## Other licences inside a package ({len(BUNDLED)})",
        "",
        "| package | carries | used by |",
        "|---|---|---|",
        *(f"| {name} | {carries} | {used} |" for name, carries, used in BUNDLED),
        "",
        f"## Python: API and worker ({len(python)})",
        "",
        *_table(python),
        "",
        f"## Web app ({len(web)})",
        "",
        "Includes the builds for other platforms, of which an install takes only its own.",
        "",
        *_table(web),
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8")
    NOTICES.write_text(render_notices(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(REPO)} and {NOTICES.name}")
