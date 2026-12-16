"""What reading a job link gives: the posting, or the reason it can't be used."""

from dataclasses import asdict, dataclass, field


class IntakeError(Exception):
    """A link that can't be used, or a posting that can't be read. The message is written for the user."""


@dataclass
class Posting:
    site: str
    job_url: str
    title: str = ""
    company: str = ""
    location: str = ""
    description: str = ""
    apply_url: str | None = None
    salary: str | None = None
    applicants: int | None = None
    closed: bool = False
    notes: list = field(default_factory=list)   # things worth telling the user (a missing field, a guess)

    def as_job(self) -> dict:
        """The dict shape the rest of the program uses for a job."""
        job = asdict(self)
        job.pop("applicants"), job.pop("closed"), job.pop("notes")
        return job

    def missing(self) -> list[str]:
        return [name for name in ("title", "company", "location", "description") if not getattr(self, name).strip()]


def clean_text(value) -> str:
    return " ".join(str(value or "").split())
