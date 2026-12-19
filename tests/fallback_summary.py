"""Checks which of your own summaries a job gets. Run it:  python -m tests.fallback_summary"""

from documents.fallback_summary import choose_summary, fallback_problems

IT = {"name": "it_support", "titles": ["help desk", "IT support"], "summary": "IT text."}
RESUME = {"summary": "Default text.", "summary_fallbacks": [
    IT, {"name": "clerk", "titles": ["clerk", "support"], "summary": "Clerk text."}]}


def _check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    _check("no match uses the default", choose_summary("Office Coordinator", RESUME), ("default", "Default text."))
    _check("capitalization is ignored", choose_summary("HELP DESK Analyst I", RESUME), ("it_support", "IT text."))
    _check("the first match wins", choose_summary("IT Support Technician", RESUME), ("it_support", "IT text."))
    _check("only whole words match", choose_summary("Clerkship Lead", RESUME), ("default", "Default text."))
    _check("a resume with no list works", choose_summary("Clerk", {"summary": "Mine."}), ("default", "Mine."))
    broken = {"summary": "Mine.", "summary_fallbacks": ["x", {"name": "a", "titles": ["clerk"]}, {"titles": "clerk", "summary": "y"}]}
    _check("unusable entries are skipped", choose_summary("Clerk", broken), ("default", "Mine."))
    _check("good entries pass the check", fallback_problems(RESUME), [])
    _check("every unusable entry is reported", len(fallback_problems(broken)), 4)
    _check("a repeated name is reported", len(fallback_problems({"summary_fallbacks": [IT, IT]})), 1)
    _check("a list is required", len(fallback_problems({"summary_fallbacks": {}})), 1)
    print("all passed")


if __name__ == "__main__":
    main()
