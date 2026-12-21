"""Checks how a page after Submit is read, with made-up pages. Run it:  python -m tests.submit_outcome"""

from datetime import datetime
from pathlib import Path

from applying.park_reasons import SUBMIT_CAPTCHA, SUBMIT_CODE, SUBMIT_REJECTED
from applying.submit.classify_outcome import classify, CONFIRMED, PROBLEM, Signals, UNVERIFIED
from applying.submit.page_evidence import await_outcome, save_evidence


def _selftest() -> None:
    form = Signals(url="https://jobs.example.com/apply", text="First name\nResume\n* indicates a required field\nSubmit application", fields=9)

    def after(**kw) -> Signals:
        return Signals(**{**form.__dict__, **kw})

    def check(label, outcome, status, reason=""):
        assert outcome.status == status and outcome.reason == reason, (label, outcome)
        print(f"ok  {label}: {outcome.status}" + (f" ({outcome.reason})" if outcome.reason else ""))

    check("thank-you page", classify(after(url="https://jobs.example.com/apply/thanks", text="Thank you for applying! We have received your application.", fields=0), form), CONFIRMED)
    check("confirmation address only", classify(after(url="https://x.example.com/confirmation?for=1", text="Done", fields=0), form), CONFIRMED)
    check("wording but form still there", classify(after(text=form.text + "\nThank you for applying"), form), UNVERIFIED)
    check("form gone, no wording", classify(after(text="Loading", fields=0), form), UNVERIFIED)
    check("nothing changed", classify(after(), form), UNVERIFIED)
    check("old legend is not an error", classify(after(text=form.text + "\n* indicates a required field"), form), UNVERIFIED)
    check("new error text", classify(after(text=form.text + "\nFirst name is required"), form), PROBLEM, SUBMIT_REJECTED)
    check("a blank field", classify(after(text=form.text + "\nPhone can't be blank"), form), PROBLEM, SUBMIT_REJECTED)
    check("invalid fields", classify(after(invalid=2), form), PROBLEM, SUBMIT_REJECTED)
    check("bot check frame", classify(after(challenges=1), form), PROBLEM, SUBMIT_CAPTCHA)
    check("bot check words", classify(after(text=form.text + "\nPlease verify you are human"), form), PROBLEM, SUBMIT_CAPTCHA)
    check("security code page", classify(after(text="Enter the security code we emailed you", fields=1, code_inputs=1), form), PROBLEM, SUBMIT_CODE)
    check("bot badge that was there all along", classify(after(challenges=1), after(challenges=1)), UNVERIFIED)

    class FakeFrame:
        def __init__(self, data): self.data = data
        def evaluate(self, _js): return self.data

    class FakePage:
        def __init__(self, frames, url): self.frames, self.url = frames, url
        def screenshot(self, path, timeout=0): Path(path).write_bytes(b"png")

    page = FakePage([FakeFrame({"text": "Thank you for applying", "fields": 0, "invalid": 0, "code": 0, "challenge": 0}),
                     FakeFrame({"text": "", "fields": 0, "invalid": 0, "code": 0, "challenge": 0})], "https://x.example.com/thanks")
    ticks = iter(range(100))
    outcome, now = await_outcome(page, form, wait_seconds=5, sleep=lambda s: None, clock=lambda: next(ticks))
    check("await_outcome sees the thank-you page", outcome, CONFIRMED)
    stuck = FakePage([FakeFrame({"text": form.text, "fields": 9, "invalid": 0, "code": 0, "challenge": 0})], form.url)
    ticks = iter(range(100))
    outcome, now = await_outcome(stuck, form, wait_seconds=3, sleep=lambda s: None, clock=lambda: next(ticks))
    check("await_outcome gives up as unverified", outcome, UNVERIFIED)
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        files = save_evidence(Path(folder), page, now, outcome, when=datetime(2026, 12, 5, 13, 0, 0))
        assert [f.name for f in files] == ["submit_2026-12-05_130000.txt", "submit_2026-12-05_130000.png"], files
        assert "Outcome: unverified" in files[0].read_text(encoding="utf-8")
        print("ok  evidence files:", ", ".join(f.name for f in files))
    print("all checks passed")


if __name__ == "__main__":
    _selftest()
