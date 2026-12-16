"""The optional, private answers to voluntary self-identification questions (resume.json "self_identification")."""

import json
import re
from pathlib import Path

from console.colors import paint
from console.prompts import ask_text

# Optional private answers for voluntary self-identification questions (resume.json "self_identification").
# The wordings are suggestions only: a typed value works too, and forms match loosely ("Asian" matches "Asian (Not Hispanic or Latino)").
SELF_ID_FIELDS = [
    ("gender", "Gender", ["Male", "Female", "Non-binary"]),
    ("race_ethnicity", "Race / ethnicity", ["Asian", "Black or African American", "Hispanic or Latino", "White",
                                            "American Indian or Alaska Native",
                                            "Native Hawaiian or Other Pacific Islander", "Two or More Races"]),
    ("veteran_status", "Veteran status", ["I am not a protected veteran",
                                          "I identify as one or more of the classifications of protected veteran"]),
    ("disability_status", "Disability status", ["No, I do not have a disability",
                                                "Yes, I have a disability, or have had one in the past"]),
    ("nationality", "Nationality", []),
    ("sexual_orientation", "Sexual orientation", ["Heterosexual", "Gay or Lesbian", "Bisexual"]),
    ("transgender", "Transgender", ["No", "Yes"]),
]


def ask_self_identification() -> dict:
    """Ask for each field: a number picks a suggested wording, text is used as typed, Enter leaves it empty."""
    answers = {}
    for key, label, options in SELF_ID_FIELDS:
        print(f"\n  {paint(label, 'cyan', True)}")
        for i, option in enumerate(options, start=1):
            print(f"    {paint(i, 'cyan', True)}) {option}")
        reply = ask_text(f"{label} (number" + (", " if options else "") + "or text, Enter to skip)").strip()
        if reply.isdigit() and 1 <= int(reply) <= len(options):
            reply = options[int(reply) - 1]
        if reply:
            answers[key] = reply
    return answers


def write_self_identification(resume_file: Path, answers: dict) -> None:
    """Fill the empty "key": "" lines of the self_identification block, keeping the template's layout."""
    text = resume_file.read_text(encoding="utf-8")
    start = text.find('"self_identification"')
    if start < 0 or not answers:
        return
    block_end = text.find("}", start)
    block = text[start:block_end]
    for key, value in answers.items():
        block = re.sub(rf'("{key}"\s*:\s*)""', lambda m: m.group(1) + json.dumps(value, ensure_ascii=False), block, count=1)
    resume_file.write_text(text[:start] + block + text[block_end:], encoding="utf-8")
