"""A job in one short piece of text, for progress lines."""


def short_label(row) -> str:
    parts = [str(row.get(c)).strip() for c in ("title", "company") if str(row.get(c) or "").strip() not in ("", "nan", "None")]
    label = " · ".join(parts) or str(row.get("job_url", ""))
    return label if len(label) <= 60 else label[:59].rstrip() + "…"
