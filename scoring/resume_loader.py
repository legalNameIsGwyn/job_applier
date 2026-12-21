"""Your resume (resume.json of the active profile), and the short version of it that goes into prompts."""

import functools
import json
import re

from config.profile_loader import read_resume
from config.settings import RESUME_FILE


@functools.lru_cache(maxsize=1)
def load_resume() -> dict:
    """Load resume data from JSON file, with its "extends" parent merged in (cached after the first read)."""
    return read_resume(RESUME_FILE)


def resume_facts(resume: dict, extras: bool = False) -> str:
    """Compact, duplicate-free view of the resume for prompts (and for number checking).

    extras adds `interests` and `transferable_experience`, which only bridge mode uses.
    """
    facts = {
        "summary": resume.get("summary", ""),
        "work_authorization": resume.get("work_authorization", ""),
        "availability": resume.get("availability", ""),
        "skills": resume.get("skills", []),
        "experience": [
            {
                "role": e.get("role"),
                "company": e.get("company"),
                "years": e.get("years"),
                "details": e.get("bullets") or sentences(e.get("description", "")),
            }
            for e in resume.get("experience", [])
        ],
        "projects": [
            {
                "name": p["name"],
                "details": p.get("bullets") or [p.get("description", "")],
                "tech": p.get("skills", []),
            }
            for p in resume.get("projects", [])
        ],
        "certifications": [{"name": c["name"], "date": c.get("date")} for c in resume.get("certifications", [])],
        "education": resume.get("education", []),
    }
    if extras:
        facts["interests"] = resume.get("interests", [])
        facts["transferable_experience"] = resume.get("transferable_experience", [])
    return json.dumps({k: v for k, v in facts.items() if v}, indent=1)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=\.)\s+", text.strip()) if s.strip()]


def contact_for(resume: dict, place: str | None = None) -> dict:
    """The contact details to apply with for a job found by searching `place` (None = your first search location).

    contact.addresses in resume.json lists addresses per place: {"Lomita, CA": [{"address": ..., "zip": ...}, ...]}.
    Only the FIRST address listed for the place is used; the others are kept for you to move to the top. An entry can
    set its own "location" when the address is in a different city from the place searched. A place with no addresses
    listed uses the contact's own location, address and zip.
    """
    from scraping.locations import same_place, search_locations   # imported here: it loads the settings
    contact = {k: v for k, v in (resume.get("contact") or {}).items() if k != "addresses"}
    place = place or search_locations()[0]
    addresses = (resume.get("contact") or {}).get("addresses") or {}
    listed = next((v for k, v in addresses.items() if not k.startswith("_") and same_place(k, place)), None)
    if isinstance(listed, dict):
        listed = [listed]
    first = next((a for a in listed or [] if isinstance(a, dict)), None)
    if first:
        contact.pop("county", None)   # it belongs to the contact's own address
        contact.update({k: v for k, v in first.items() if not k.startswith("_")})
        contact["location"] = first.get("location") or place
    return contact


def resume_values(resume: dict, place: str | None = None) -> dict:
    """Placeholders available to the answers in config/answers.py. place = the location whose search found the job."""
    contact = contact_for(resume, place)
    experience = resume.get("experience") or [{}]
    recent = experience[0] if isinstance(experience[0], dict) else {}   # newest job first
    sid = resume.get("self_identification") or {}
    education = resume.get("education") or [{}]
    studied = education[0] if isinstance(education[0], dict) else {}   # the first one listed
    words = resume.get("name", "").split()
    digits = re.sub(r"\D", "", contact.get("phone", ""))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    phone_national = f"{digits[:3]}-{digits[3:6]}-{digits[6:]}" if len(digits) == 10 else contact.get("phone", "")
    location = contact.get("location", "")
    parts = [part.strip() for part in location.split(",")]
    city, state = parts[0], (parts[1] if len(parts) > 1 else "")   # "Norfolk, VA, United States" -> VA

    def url(value: str, base: str) -> str:
        value = (value or "").strip()
        return value if not value or value.startswith("http") else f"{base}{value}"

    given = (resume.get("legal_name") or resume.get("name", "")).split()[:-1]   # "Ana Maria D Cruz" -> Ana Maria
    while len(given) > 1 and len(given[-1].strip(".")) == 1:
        given.pop()

    return {
        "first": words[0] if words else "",
        "last": words[-1] if words else "",
        "full": resume.get("name", ""),
        "legal_name": resume.get("legal_name") or resume.get("name", ""),
        "legal_first": " ".join(given) or (words[0] if words else ""),
        "email": contact.get("email", ""),
        "phone": contact.get("phone", ""),
        "phone_national": phone_national,
        "location": location,
        "city": city,
        "state": state,
        "county": contact.get("county", ""),
        "address": contact.get("address", ""),
        "zip": contact.get("zip", ""),
        "recent_title": recent.get("role", ""),
        "recent_employer": recent.get("company", ""),
        "school": studied.get("school", ""),
        "linkedin_url": url(contact.get("linkedin", ""), "https://www.linkedin.com/in/"),
        "github_url": url(contact.get("github", ""), "https://github.com/"),
        "gitlab_url": url(contact.get("gitlab", ""), "https://gitlab.com/"),
        "availability": resume.get("availability", ""),
        "work_authorization": resume.get("work_authorization", ""),
        "gender": sid.get("gender", ""),
        "race_ethnicity": sid.get("race_ethnicity", ""),
        "veteran_status": sid.get("veteran_status", ""),
        "disability_status": sid.get("disability_status", ""),
        "nationality": sid.get("nationality", ""),
        "sexual_orientation": sid.get("sexual_orientation", ""),
        "transgender": sid.get("transgender", ""),
    }
