"""Checks the answers about pay, travel, onsite work and past employers. Run it:  python -m tests.job_answers

No browser and no model: it only asks the rules in config/answers.py.
"""

import tempfile
from pathlib import Path

import filtering.title_company as filters
from filtering.title_company import filter_reason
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


def saved_or_drafted(label: str, learned: str):
    """The answer to a long question, with these saved answers and a model that always has something to say."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "learned.json"
        file.write_text(learned, encoding="utf-8")
        answerer = Answerer(RESUME, {"title": "Tester", "company": "Acme"}, ask=lambda _prompt: "", learned_file=file, ask_unknown=False,
                            draft_free_text=True, drafter=lambda _question: "a draft")
        return answerer.answer({"label": label, "kind": "textarea", "options": []})[0]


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
    for label, wanted in [
        ("Are you willing to relocate to the location where this role is based, if required?", None), ("Would you relocate to New York City?", None),
        ("Are you open to relocating to another state?", None), ("Can you commute to this location?", None),
        ("Are you legally authorized to work in the location where this role is based?", "Yes"), ("Do you require visa sponsorship or relocation assistance?", "No"),
        ("Location", "Norfolk, VA"), ("What is your current location?", "Norfolk, VA"), ("Where are you located?", "Norfolk, VA"), ("Location (City)", "Norfolk"),
        ("Do you live in the city of Torrance?", None), ("Do you live in the city of Torrance, in the state of California?", None),
        ("Will you be able to work in New York City?", None), ("Are you legally authorized to work in New York City?", "Yes"),
        ("City", "Norfolk"), ("What city do you live in?", "Norfolk"), ("City, State", "Norfolk"), ("Please enter your city", "Norfolk"),
        ("Are you a resident of the state of California?", None), ("Have you lived outside this country?", None),
        ("Are you authorized to work in this country?", "Yes"), ("Do you have the right to work in New York City?", "Yes"),
        ("Will you require sponsorship to work in this country?", "No"), ("State/Province", "VA"), ("Please state your reason for applying", None), ("Please state your notice period", "None"), ("What state do you reside in?", "VA"),
        ("Country", "United States"), ("What country do you live in?", "United States")]:
        check(f"{label} [typed]", ask(label, "text"), wanted)
    canada, here = "Are you legally authorized to work in Canada?", "Are you legally authorized to work in the country where this job is based?"
    for label, place, wanted in [
        (canada, "", None), ("Do you have the right to work in the UK?", "", None), ("Will you require sponsorship to work in Germany?", "", None),
        ("Are you authorized to work in the United States and Canada?", "", None), ("Do you hold a work permit for the E.U.?", "", None),
        (here, "Toronto, Ontario, Canada", None), ("Will you now or in the future require visa sponsorship?", "London, United Kingdom", None),
        (here, "Norfolk, VA", "Yes"), (here, "Mexico, MO", "Yes"), (here, "", "Yes"), ("Are you authorized to work in New Mexico?", "", "Yes"),
        ("Are you authorized to work in the U.S.?", "Toronto, Ontario, Canada", "Yes"), ("Will you require sponsorship to work in the US?", "", "No"),
        ("Are you authorized to work in Indiana?", "", "Yes"), ("Have you ever worked for us before?", "Toronto, Ontario, Canada", "No")]:
        check(f"{label} [{place or 'no place'}]", ask(label, location=place), wanted)
    check("your saved answer about Canada is used, and none is made up", (saved_or_drafted(canada, '{"are you legally authorized to work in canada": "No"}'), saved_or_drafted(canada, "{}")), ("No", None))
    moving = "Are you willing to relocate?"
    check("moving is never drafted, but your saved answer is used", (saved_or_drafted(moving, "{}"), saved_or_drafted(moving, '{"are you willing to relocate": "Yes"}'),
                                                                     saved_or_drafted("Why this job?", "{}")), (None, "Yes", "a draft"))
    check("U.S. person, on a work visa", ask("Are you a U.S. Person?", resume={**RESUME, "work_authorization": "H-1B"}), None)
    check("the company is in your resume", ask("Have you worked for us before?", company="Initech"), "Yes")
    much = "What percentage are you willing to travel?"
    for options, wanted in [(["0-25%", "Up to 50%"], "Up to 50%"), (["0-25%", "26-75%", "76-100%"], "26-75%"), (["0-10%", "11-25%"], None)]:
        check(f"{much} {options}", ask(much, "select", options), wanted)
    check(f"{much} [typed]", ask(much, "text"), "50%")
    settings.SALARY_IF_NOT_POSTED = 45000   # $21.63 an hour
    from_17 = "Great team. Pay: From $17.00 per hour"
    for posted, text, wanted in [("$19 - $23 per hour", "", "$22 per hour"), ("$18 - $21.80 per hour", "", "$21.63 per hour"), ("$23 - $27 per hour", "", "$23 per hour"),
                                 ("$40,000 - $50,000 per year", "", "$45,000 per year"), ("$17 per hour", from_17, "$22 per hour"), ("$17 per hour", "", "$17 per hour"),
                                 ("", "Salary $40k - $60k", "$45,000 per year"), ("$3,000 - $4,000 per month", "", "$3,750 per month")]:
        check(f"you want $45,000 [{posted or text}]", ask(pay, "text", salary=posted, description=text), wanted)
    check("asked per year [hourly job]", ask("Desired annual salary", "text", salary="$19 - $23 per hour"), "$45,000 per year")
    check("asked per hour [yearly job]", ask("Desired hourly pay", "text", salary="$40,000 - $50,000 per year"), "$22 per hour")
    check("only digits", ask(pay, "text", salary="$40,000 - $50,000 per year", number=True), "45000")
    skips = lambda salary, text="": bool(filter_reason("Clerk", "Acme", text, salary))
    for salary, text, wanted in [("$16 - $19 per hour", "", True), ("$19 - $23 per hour", "", False), ("$23 - $27 per hour", "", False), ("$34,594 per year", "", True),
                                 ("$17 per hour", "Pay: $17.00 per hour", True), ("$17 per hour", from_17, False), ("$17 per hour", "Up to 40 hours. $17+ per hour", False), ("", "", False),
                                 ("", "Pay: $16.20 - $20.08/Hour", True), ("", "You get a $500 per month stipend", False), ("CA$30,000 per year", "", False)]:
        check(f"skipped for pay: {salary or 'no pay field'} | {text}", skips(salary, text), wanted)
    check("before the description is there, one amount isn't judged", (skips("$17 per hour", None), skips("$16 - $19 per hour", None)), (False, True))
    filters.SKIP_LOW_PAY = False
    check("SKIP_LOW_PAY = False", skips("$16 - $19 per hour"), False)
    filters.SKIP_LOW_PAY = True
    settings.SALARY_IF_NOT_POSTED = settings.TRAVEL_MAX_PERCENT = None
    check("no pay set: nothing is skipped", skips("$16 - $19 per hour"), False)
    check("not set: yours to answer", (ask(pay, "text"), ask("Are you willing to travel?"), ask(much, "text")), (None, None, None))
    print("\nAll job answer checks passed.")


if __name__ == "__main__":
    main()
