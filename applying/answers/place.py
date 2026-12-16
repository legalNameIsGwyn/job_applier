"""Picks your city from a lookup that offers towns from all over ("Lomita, California, United States")."""

from applying.answers.matching import normalize, STATES


def _is_state(part: str, state: str) -> bool:
    names = {normalize(state), normalize(STATES.get(state.upper(), ""))}
    names |= {normalize(short) for short, name in STATES.items() if normalize(name) == normalize(state)}
    return normalize(part) in names - {""}


def pick_place(city: str, state: str, options: list[str]) -> str | None:
    """The option that is this city in this state. Just the city's name also counts; another state or country never does."""
    here = []
    for option in options:
        first, *rest = option.split(",")
        if normalize(first) == normalize(city):
            here.append((option, rest))
    if not normalize(city) or not here:
        return None
    if state:
        return next((o for o, rest in here if any(_is_state(part, state) for part in rest)),
                    next((o for o, rest in here if not rest), None))
    return here[0][0] if len(here) == 1 else None


def choose_place(city: str, state: str, options: list[str], search) -> str | None:
    """search(text) -> the options that typing it brings up."""
    found = pick_place(city, state, options)
    for text in ([city, f"{city}, {STATES.get(state.upper(), state)}"] if state else [city]):
        if found or not city:
            break
        found = pick_place(city, state, search(text))
    return found
