"""Checks the answers about pay, travel, onsite work and past employers. Run it:  python -m tests.job_answers

No browser and no model: it only asks the rules in config/answers.py.
"""

import tempfile
from pathlib import Path

import config.apply_settings as settings
from applying.answers.engine import Answerer

RESUME = {"name": "Jane Doe", "contact": {"location": "Norfolk, VA"}, "work_authorization": "Green Card holder",
          "experience": [{"role": "Engineer", "company": "Initech Corp.", "years": "03/2025 - 03/2026"}]}
YES_NO = ["Yes", "No"]


def ask(label: str, kind: str = "buttons", options=None, resume=RESUME, number=False, **job):
    with tempfile.TemporaryDirectory() as folder:
        answerer = Answerer(resume, {"title": "Tester", "company": "Acme", **job}, ask=lambda _prompt: "",
                            learned_file=Path(folder) / "none.json", ask_unknown=False, draft_free_text=False)
        options = (YES_NO if options is None else options) if kind != "text" else []
        return answerer.answer({"label": label, "kind": kind, "options": options, "number": number})[0]


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label} -> {wanted}")


def main() -> None:
    settings.SALARY_IF_NOT_POSTED, settings.ONSITE_DAYS_MAX, settings.TRAVEL_MAX_PERCENT = 52000, 5, 50
    pay = "What is your desired salary?"
    for posted, wanted in [("$17 - $22 per hour", "$17 per hour"), ("$74,668 - $108,917 per year", "$74,668 per year"), ("$80k - $100k", "$80,000 per year"),
                           ("$80 - $100k", "$80,000 per year"), ("$25.50/hr", "$25.50 per hour"), ("", "$52,000 per year"), ("CA$50,000 per year", None),
                           ("$5,000", None)]:
        check(f"{pay} [{posted}]", ask(pay, "text", salary=posted), wanted)
    check("pay quoted in the posting's text", ask(pay, "text", description="The pay range is $20 - $24 per hour."), "$20 per hour")
    check("Desired annual salary [hourly job]", ask("Desired annual salary", "text", salary="$20 per hour"), "$41,600 per year")
    check("Desired hourly pay [none posted]", ask("Desired hourly pay", "text"), "$25 per hour")
    check("a number box gets only digits", ask(pay, "text", salary="$74,668 per year", number=True), "74668")
    check("Please share your anticipated salary expectations", ask("Please share your anticipated salary expectations; including a specific dollar amount or preferred range.", "text", salary="$60,000 - $70,000 per year"), "$60,000 per year")
    for label, wanted in [
        ("What is your current salary?", None), ("Is this salary range acceptable?", None),
        ("I am comfortable with the requirement to travel up to 20% of the time to client sites and to the Mountain View, CA office as needed.", "Yes"),
        ("Are you willing to travel?", "Yes"), ("Are you willing to travel up to 75% of the time?", None), ("Can you reliably travel to our Springfield office daily?", None),
        ("Are you open to working in person 2-3 times per week?", "Yes"), ("Are you able to work onsite 5 days per week?", "Yes"),
        ("Are you able to work onsite 6 days per week?", None), ("Are you able to work onsite 4 days per week in Springfield?", None),
        ("Are you only able to work remote, not onsite?", None),
        ("Have you previously been employed by Acme Solutions?", "No"), ("Have you ever worked for this company?", "No"),
        ("Are you a current employee of Acme?", "No"), ("Have you ever worked for Initech?", "Yes"),
        ("Have you ever been employed and or applied for employment by this company?", None),
        ("Do you have family members currently employed by this company?", None), ("Have you ever worked for a government agency?", None),
        ("Are you subject to a Non-Solicitation Agreement from your current or previous employer?", "No"),
        ("Do you have a non-compete agreement?", "No"), ("Are you willing to sign a non-compete?", None),
        ("This position may require access to export-controlled information subject to U.S. regulations. Are you a U.S. Person as defined by law?", "Yes"),
        ("Are you a U.S. citizen?", None),
        ("Do you have at least 6 months of full-time, post-graduation software development work experience?", "Yes"),
        ("Do you have at least 6 years of software development experience?", None)]:
        check(label, ask(label), wanted)
    check("U.S. person, on a work visa", ask("Are you a U.S. Person?", resume={**RESUME, "work_authorization": "H-1B"}), None)
    check("the company is in your resume", ask("Have you worked for us before?", company="Initech"), "Yes")
    much = "What percentage are you willing to travel?"
    for options, wanted in [(["0-25%", "Up to 50%"], "Up to 50%"), (["0-25%", "26-75%", "76-100%"], "26-75%"), (["0-10%", "11-25%"], None)]:
        check(f"{much} {options}", ask(much, "select", options), wanted)
    check(f"{much} [typed]", ask(much, "text"), "50%")
    settings.SALARY_IF_NOT_POSTED = settings.TRAVEL_MAX_PERCENT = None
    check("not set: yours to answer", (ask(pay, "text"), ask("Are you willing to travel?"), ask(much, "text")), (None, None, None))
    print("\nAll job answer checks passed.")


if __name__ == "__main__":
    main()
