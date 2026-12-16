"""Short values and the way these commands stop with a message."""

from console.colors import bad


def fail(text: str) -> None:
    print(bad(text))
    raise SystemExit(1)


def short(value, width: int = 46) -> str:
    text = " ".join(repr(value).split())
    return text if len(text) <= width else text[: width - 1] + "…"
