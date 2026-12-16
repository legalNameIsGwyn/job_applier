"""Bridge lines: one honest sentence that ties something real on your resume to a requirement the posting asks for and
you lack ("I supported end users daily as a full stack developer"). It never claims the requirement itself. Hard
requirements (clearance, work authorization, licenses) are never bridged.
"""

import config.settings as _settings
from config.settings import DESCRIPTION_CHARS_WRITING
from config.writing_style import BRIDGE_PROMPT, STYLE_RULES, TRUTH_RULES
from console.colors import paint
from console.layout import INDENT, LABEL, wrap
from console.lines import say
from documents.style_checks import clean_style, slop_flags, unsupported_numbers
from llm import ollama_client
from llm.prompt_template import fill_prompt
from scoring.resume_loader import resume_facts

MAX_BRIDGE_LINES = getattr(_settings, "MAX_BRIDGE_LINES", 2)
BRIDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "bridges": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"requirement": {"type": "string"}, "source": {"type": "string"}, "line": {"type": "string"}},
                "required": ["requirement", "source", "line"],
            },
        }
    },
    "required": ["bridges"],
}


def bridge_line(b: dict, show_source: bool = False) -> None:
    """   bridge   <requirement>
                → <resume line>"""
    say("bridge", b["requirement"], "orange")
    pad = INDENT + " " * (LABEL + 1)
    line = b["line"] + (f"  [from: {b['source']}]" if show_source and b.get("source") else "")
    print(wrap(line, pad + paint("→ ", "gray"), pad + "  "))


def bridgeable_gaps(job: dict) -> list[str]:
    """Requirements worth bridging: the detailed check's missing list without hard blockers, else the model's gaps."""
    missing = job.get("compat_missing")
    if missing:
        return [m["text"] for m in missing if isinstance(m, dict) and m.get("text") and not m.get("hard")
                and m.get("kind") != "license_or_certification"]
    return [g for g in (job.get("gaps") or []) if isinstance(g, str) and g.strip()][:6]


def _bridge_sources(resume: dict) -> list[str]:
    """Things on the resume a bridge line may come from."""
    items = []
    for e in resume.get("experience", []):
        items += [e.get("role"), e.get("company")]
    items += [p.get("name") for p in resume.get("projects", [])]
    items += [c.get("name") for c in resume.get("certifications", [])]
    items += resume.get("transferable_experience", []) + resume.get("interests", []) + resume.get("skills", [])
    return [str(i).strip() for i in items if i and str(i).strip()]


def _real_source(source: str, resume: dict) -> bool:
    s = " ".join(str(source).lower().split())
    return len(s) >= 3 and any(s in item.lower() or item.lower() in s for item in _bridge_sources(resume))


def suggest_bridges(job: dict, resume: dict, ask=None) -> list[dict]:
    """[{"requirement", "source", "line"}] for up to MAX_BRIDGE_LINES requirements, or [] if nothing honest connects.

    Every line must name a real item on the resume as its source, contain no numbers that aren't in the resume
    or the posting, and pass the AI-phrasing check. Lines that fail are dropped, never repaired.
    """
    gaps = bridgeable_gaps(job)
    if not gaps or MAX_BRIDGE_LINES < 1:
        return []
    facts = resume_facts(resume, extras=True)
    prompt = fill_prompt(
        "BRIDGE_PROMPT", BRIDGE_PROMPT,
        resume_facts=facts, job_title=job["title"], company=job["company"],
        description=(job.get("description") or "")[:DESCRIPTION_CHARS_WRITING],
        missing="\n".join(f"- {g}" for g in gaps), truth_rules=TRUTH_RULES, style_rules=STYLE_RULES,
        max_lines=MAX_BRIDGE_LINES,
    )
    raw = (ask or ollama_client.ask_json)(prompt, BRIDGE_SCHEMA)
    allowed = facts + " " + job["title"] + " " + (job.get("description") or "")
    out = []
    for item in (raw.get("bridges") if isinstance(raw, dict) else None) or []:
        if not isinstance(item, dict):
            continue
        line, source = clean_style(str(item.get("line", ""))), " ".join(str(item.get("source", "")).split())
        requirement = " ".join(str(item.get("requirement", "")).split())
        if not (20 <= len(line) <= 300 and requirement) or not _real_source(source, resume):
            continue
        if unsupported_numbers(line, allowed) or slop_flags(line):
            continue
        out.append({"requirement": requirement, "source": source, "line": line})
    return out[:MAX_BRIDGE_LINES]


def review_bridges(bridges: list[dict], ask=input) -> list[dict]:
    """Let you accept, edit or skip each proposed line (--suggest-bridges). An edited line is yours as written."""
    kept = []
    for b in bridges:
        print(f"\n  Requirement:      {b['requirement']}\n  From your resume: {b['source']}\n  Line:             {b['line']}")
        while True:
            reply = ask("  [A]ccept, [E]dit, [S]kip (Enter = accept): ").strip().lower()
            if reply in ("", "a"):
                kept.append(b)
                break
            if reply == "s":
                break
            if reply == "e":
                text = clean_style(ask("  Your line: "))
                if text:
                    kept.append({**b, "line": text})
                    break
    return kept
