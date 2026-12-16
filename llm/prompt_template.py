"""Filling in the {placeholders} of a prompt from config/."""


def fill_prompt(name: str, template: str, /, config_file: str = "config/writing_style.py", **values) -> str:
    """Fill a prompt template; explain clearly if it has a typo. name and config_file say where to fix it."""
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError) as e:
        raise ValueError(
            f"{name} in {config_file} has a problem ({e!r}). "
            f"Allowed placeholders: {', '.join('{' + k + '}' for k in values)}. "
            "Write a literal brace as {{ or }}."
        ) from None
