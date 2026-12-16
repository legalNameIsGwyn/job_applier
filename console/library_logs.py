"""Showing jobspy's own log messages as [SCRAPER] lines."""

import logging

from console.lines import tag


class LibraryLogs(logging.Handler):
    """Shows warnings and errors from jobspy as [SCRAPER] lines instead of 'ERROR:jobspy.linkedin:...'."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            site = record.name.split(".", 1)[1] if "." in record.name else record.name
            tag("SCRAPER", f"{site}: {record.getMessage()}", "bad" if record.levelno >= logging.ERROR else "warn")
        except Exception:
            self.handleError(record)


def route_library_logs() -> None:
    """Send jobspy's own log messages through tag(). Its wording is kept; every message is shown."""
    lib = logging.getLogger("jobspy")
    lib.handlers = [h for h in lib.handlers if not isinstance(h, LibraryLogs)] + [LibraryLogs(logging.WARNING)]
    lib.propagate = False   # otherwise the root handler (scoring/model_score.py) prints each message a second time
