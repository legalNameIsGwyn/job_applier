"""The doorway between the program and whoever is using it.

The working code (scoring, filling forms, syncing the sheet...) should not print or call input() itself. It calls
these functions, and the view that is in use decides what that means. Today there is one view, the terminal. A web
page or a test is one more class with the same methods, switched on with use().

    from views import ui
    ui.tag("SCRAPER", "Found 12 jobs")
    reply = ui.ask("Submit this application? ")
"""

from console import job_card as card, layout, lines, prompts


class TerminalView:
    """Prints to the terminal and reads the keyboard."""

    banner = staticmethod(lines.banner)
    step = staticmethod(lines.step)
    job_head = staticmethod(lines.job_head)
    decision = staticmethod(lines.decision)
    say = staticmethod(lines.say)
    note = staticmethod(lines.note)
    tag = staticmethod(lines.tag)
    job_card = staticmethod(card.job_block)
    confirm = staticmethod(prompts.confirm)

    @staticmethod
    def heading(title: str, extra: str = "") -> None:
        print(layout.section(title, extra))

    @staticmethod
    def show(text: str = "") -> None:
        """Text that is already laid out. With nothing: an empty line."""
        print(text)

    @staticmethod
    def ask(prompt: str = "") -> str:
        return input(prompt)


_view = TerminalView()


def use(view) -> None:
    """Show everything through another view from now on."""
    global _view
    _view = view


def banner(*args, **kwargs) -> None:
    """The header of a run: profile, mode, model, resume, minimum score, start time."""
    _view.banner(*args, **kwargs)


def step(*args, **kwargs) -> None:
    """The header of a stage."""
    _view.step(*args, **kwargs)


def job_head(*args, **kwargs) -> None:
    """Title, company and link of the job being worked on."""
    _view.job_head(*args, **kwargs)


def decision(kind: str, text: str) -> None:
    """What was decided: kind is ok, bad, skip or warn."""
    _view.decision(kind, text)


def say(*args, **kwargs) -> None:
    """A labelled fact: label, text, color."""
    _view.say(*args, **kwargs)


def note(text: str) -> None:
    """A gray explanation."""
    _view.note(text)


def tag(name: str, text: str = "", kind: str | None = None) -> None:
    """A progress line from one part of the program: [NAME] text."""
    _view.tag(name, text, kind)


def job_card(*args, **kwargs) -> None:
    """One job's full picture."""
    _view.job_card(*args, **kwargs)


def heading(title: str, extra: str = "") -> None:
    _view.heading(title, extra)


def show(text: str = "") -> None:
    """Text that is already laid out. With nothing: an empty line."""
    _view.show(text)


def ask(prompt: str = "") -> str:
    """Ask, and wait for the answer."""
    return _view.ask(prompt)


def confirm(question: str) -> bool:
    """A yes/no question. Anything but y or yes is a no."""
    return _view.confirm(question)
