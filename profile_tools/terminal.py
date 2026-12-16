"""Small terminal helpers the profile commands share: the banner, the numbered steps, short values."""

import re

from console.colors import bad, paint


def banner(title: str, subtitle: str = "") -> None:
    inner = max(len(title), len(subtitle)) + 4
    print(paint("┏" + "━" * inner + "┓", "blue"))
    print(paint("┃", "blue") + "  " + paint(title.ljust(inner - 2), "white", True) + paint("┃", "blue"))
    if subtitle:
        print(paint("┃", "blue") + "  " + paint(subtitle.ljust(inner - 2), "gray") + paint("┃", "blue"))
    print(paint("┗" + "━" * inner + "┛", "blue"))


def step(n: int, total: int, title: str) -> None:
    print()
    print(paint(f"Step {n} of {total}", "cyan", True) + "  " + paint("●" * n + "○" * (total - n), "blue"))
    print(paint(title, "white", True))


def note(text: str) -> None:
    print(paint("  " + text, "gray"))


def fail(message: str) -> None:
    raise SystemExit(bad(message))


def as_list(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"[,;\n]", text) if p.strip()]


def short(value, width: int = 52) -> str:
    text = " ".join(str(value).split()) if not isinstance(value, str) else " ".join(value.split())
    if isinstance(value, str) and len(value) > 60:
        text = text[:width] + f"…  ({len(value)} characters)"
    elif len(text) > width + 20:
        text = text[:width + 20] + "…"
    return text
