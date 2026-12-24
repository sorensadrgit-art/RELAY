"""scripts/contrast.py: WCAG 2.x contrast of every text token on every surface token,
for each theme block in apps/web/app/globals.css (audit A-1, G-10)."""

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from contrast import check, parse_themes, ratio  # noqa: E402

SAMPLE = """
@theme {
  --color-background: #000000;
  --color-foreground: #ffffff;
  --color-muted: #777777;
}
[data-theme="light"] {
  --color-background: #ffffff;
  --color-foreground: #000000;
  --color-muted: #777777;
}
[data-theme="contrast"] {
  --color-background: #000000;
  --color-foreground: #ffffff;
  --color-muted: #ffffff;
}
"""


def test_ratio_black_on_white_is_21() -> None:
    assert ratio("#ffffff", "#000000") == pytest.approx(21.0, abs=0.01)
    assert ratio("#000000", "#ffffff") == pytest.approx(21.0, abs=0.01)


def test_parse_themes_returns_dark_light_contrast() -> None:
    themes = parse_themes(SAMPLE)
    assert set(themes) == {"dark", "light", "contrast"}
    assert themes["light"]["background"] == "#ffffff"
    assert themes["dark"]["muted"] == "#777777"


def test_check_names_the_failing_pair() -> None:
    failures = check(parse_themes(SAMPLE))
    assert any("light" in f and "muted" in f and "background" in f for f in failures)
    assert not any(f.startswith("contrast") for f in failures)


def test_repo_tokens_all_pass() -> None:
    css = (ROOT / "apps/web/app/globals.css").read_text(encoding="utf-8")
    themes = parse_themes(css)
    assert set(themes) == {"dark", "light", "contrast"}
    assert check(themes) == []


BUTTON_SAMPLE = """
@theme {
  --color-background: #ffffff;
  --color-surface: #ffffff;
  --color-elevated: #ffffff;
  --color-foreground: #000000;
  --color-accent: #eeeeee;
  --color-danger: #000000;
}
"""


def test_check_covers_button_text_on_the_accent_and_danger_fills() -> None:
    failures = check(parse_themes(BUTTON_SAMPLE))
    assert any("background on accent" in f for f in failures)
    assert not any("background on danger" in f for f in failures)
