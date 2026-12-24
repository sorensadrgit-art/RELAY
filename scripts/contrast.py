"""WCAG 2.x contrast check for the token sets in apps/web/app/globals.css.

Each theme block (the `@theme` default = dark, `[data-theme="light"]`,
`[data-theme="contrast"]`) must put every text token on every surface token at
>= 4.5:1 (>= 7:1 for the contrast theme). Exit 1 on any failure."""

import pathlib
import re
import sys

TEXT = ("foreground", "muted", "accent", "info", "warning", "success", "danger")
SURFACES = ("background", "surface", "elevated")
BUTTON_FILLS = ("accent", "danger")  # filled buttons set `text-background` on these
MIN = {"dark": 4.5, "light": 4.5, "contrast": 7.0}
_BLOCK = re.compile(r'(@theme|\[data-theme="(\w+)"\])\s*\{([^}]*)\}', re.S)
_TOKEN = re.compile(r"--color-([a-z]+):\s*(#[0-9a-fA-F]{6})")


def _lum(hex_color: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def ratio(fg: str, bg: str) -> float:
    a, b = sorted((_lum(fg), _lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def parse_themes(css: str) -> dict[str, dict[str, str]]:
    themes: dict[str, dict[str, str]] = {}
    for head, name, body in _BLOCK.findall(css):
        tokens = {k: v.lower() for k, v in _TOKEN.findall(body)}
        if tokens:
            themes["dark" if head == "@theme" else name] = tokens
    return themes


def check(themes: dict[str, dict[str, str]]) -> list[str]:
    failures = []
    for theme, tokens in themes.items():
        floor = MIN.get(theme, 4.5)
        for text in TEXT:
            for surface in SURFACES:
                if text in tokens and surface in tokens:
                    r = ratio(tokens[text], tokens[surface])
                    if r < floor:
                        failures.append(f"{theme}: {text} on {surface} = {r:.2f} < {floor}")
        for fill in BUTTON_FILLS:
            if "background" in tokens and fill in tokens:
                r = ratio(tokens["background"], tokens[fill])
                if r < floor:
                    failures.append(f"{theme}: background on {fill} = {r:.2f} < {floor}")
    return failures


def main(argv: list[str]) -> int:
    path = pathlib.Path(argv[1] if len(argv) > 1 else "apps/web/app/globals.css")
    themes = parse_themes(path.read_text(encoding="utf-8"))
    for theme, tokens in themes.items():
        print(f"[{theme}]")
        for text in TEXT:
            row = "  ".join(f"{ratio(tokens[text], tokens[s]):5.2f}" for s in SURFACES)
            print(f"  {text:<11} {row}   (on {', '.join(SURFACES)})")
        row = "  ".join(f"{ratio(tokens['background'], tokens[f]):5.2f}" for f in BUTTON_FILLS)
        print(f"  {'background':<11} {row}   (button text on {', '.join(BUTTON_FILLS)})")
    failures = check(themes)
    for f in failures:
        print("FAIL", f)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
