"""Documents for one job plus its row in the applications sheet, the same for find.py and tools.addjob."""

from documents.application_maker import choose_mode, create_application, job_folder
from sheet.job_rows import add_job_row


def make_documents(job: dict, review: bool = False, ask=input) -> tuple[bool, int]:
    """(whether a folder was just made, sheet rows added). A folder that already exists only gets its sheet row."""
    folder = job_folder(job)
    if folder.exists():
        return False, int(add_job_row(job, folder.name))
    if not create_application(job, review=review, ask=ask):
        return False, 0
    return True, int(add_job_row(job, folder.name, choose_mode(job)[0]))
