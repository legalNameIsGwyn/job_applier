"""Where the active profile searches: LOCATIONS, or just LOCATION when that list is empty."""

from config.settings import LOCATION, LOCATIONS


def search_locations() -> list[str]:
    """Every place to search, in order. The first is the profile's home location (used when a job has no other)."""
    places = [str(p).strip() for p in (LOCATIONS or [LOCATION]) if str(p).strip()]
    return places or [LOCATION]


def same_place(a: str | None, b: str | None) -> bool:
    """'Lomita, CA' and ' lomita,  ca ' are the same place."""
    norm = lambda s: " ".join((s or "").lower().replace(",", ", ").split())
    return bool(a and b) and norm(a) == norm(b)
