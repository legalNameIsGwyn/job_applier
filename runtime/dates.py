"""Today as text, and reading the dates you type."""

from datetime import date, datetime, timedelta


def today() -> str:
    return date.today().isoformat()


def parse_date(text: str | None) -> str | None:
    """Accepts 2026-11-09, 11/09/2026, 11/09, 'today', 'tomorrow', or '+7' (days from now)."""
    if not text:
        return None
    t = text.strip().lower()
    if t == "today":
        return today()
    if t == "tomorrow":
        return (date.today() + timedelta(days=1)).isoformat()
    if t.startswith(("+", "-")) and t[1:].isdigit():
        return (date.today() + timedelta(days=int(t))).isoformat()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    try:
        return datetime.strptime(t, "%m/%d").date().replace(year=date.today().year).isoformat()
    except ValueError:
        raise ValueError(f"can't read the date '{text}' (try 2026-11-09, 11/09, today, tomorrow or +7)")
