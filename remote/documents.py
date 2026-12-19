"""The resume and cover letter of a filled form, ready to send to you in Discord: the file itself, and its words as text."""

import io
from pathlib import Path

import discord

from runtime import run_log


def words(path: Path) -> str:
    """The text of a Word file, in its order, tables included. "" when it can't be read."""
    try:
        from docx import Document
        from docx.table import Table
        lines = []
        for part in Document(str(path)).iter_inner_content():
            if isinstance(part, Table):
                lines += [" | ".join(cell.text.strip() for cell in row.cells) for row in part.rows]
            else:
                bullet = (part.style.name if part.style is not None else "").startswith("List")
                lines.append(("• " if bullet and part.text.strip() else "") + part.text.strip())
        return "\n".join(lines).strip()
    except Exception as e:
        run_log.log("REMOTE", "document not read", file=path.name, error=type(e).__name__)
        return ""


def attachments(paths: list[str]) -> list[discord.File]:
    """Each file as it was sent to the site, followed by its text, which Discord shows without opening anything."""
    files = []
    for path in map(Path, paths[:5]):   # Discord takes 10 files in a message
        if not path.exists():
            continue
        files.append(discord.File(str(path)))
        text = words(path) if path.suffix.lower() == ".docx" else ""
        if text:
            files.append(discord.File(io.BytesIO(text.encode("utf-8")), filename=f"{path.stem}.txt"))
    return files
