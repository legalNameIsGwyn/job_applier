"""The compatibility numbers and the missing requirements as text."""


def compat_label(job: dict) -> str:
    """'72% rough / 58% detailed (capped)' from a job dict (queries.get_jobs), or '' when there is none."""
    parts = []
    if job.get("compat_pct") is not None:
        parts.append(f"{job['compat_pct']:g}% rough")
    if job.get("compat_detail_pct") is not None:
        parts.append(f"{job['compat_detail_pct']:g}% detailed" + (" (capped)" if job.get("compat_capped") else ""))
    return " / ".join(parts)


def describe(result: dict) -> str:
    """The same label from compute()'s result, for the line printed while scoring."""
    return compat_label({"compat_pct": result.get("pct"), "compat_detail_pct": result.get("detail_pct"),
                         "compat_capped": result.get("capped")})


def missing_label(job: dict) -> str:
    """'[HARD] Security clearance; [LICENSE] Driver's license; Kubernetes' from a job dict, or '' when nothing is missing."""
    items = [m for m in (job.get("compat_missing") or []) if isinstance(m, dict) and m.get("text")]
    def prefix(m):
        return "[HARD] " if m.get("hard") else "[LICENSE] " if m.get("kind") == "license_or_certification" else ""
    return "; ".join(prefix(m) + m["text"] for m in items)
