"""Gated read-only browser path (spec M08). The visit runs in a child process
with a scrubbed environment; Chromium can resolve only the pinned host and the
route guard aborts anything that is not a GET to it. Page text comes back as data
and is never logged."""

from collections.abc import Mapping

STOP_CODES = ("BROWSER_LOGIN", "BROWSER_CAPTCHA", "BROWSER_PAYMENT")
_KEEP = frozenset(
    {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "PLAYWRIGHT_BROWSERS_PATH"}
)


def child_env(env: Mapping[str, str]) -> dict[str, str]:
    """Only what Chromium needs to start: no RELAY_* flags, DB URLs, tokens or keys."""
    return {k: v for k, v in env.items() if k.upper() in _KEEP}


def resolver_rules(host: str, pinned: str) -> str:
    """Chromium resolves the pinned host to its policy-checked address and nothing else."""
    return f"MAP {host} {pinned}, MAP * ~NOTFOUND"


def classify_signals(password_fields: int, captcha_markers: int, card_fields: int) -> str | None:
    if password_fields:
        return "BROWSER_LOGIN"
    if captcha_markers:
        return "BROWSER_CAPTCHA"
    if card_fields:
        return "BROWSER_PAYMENT"
    return None
