"""Checks where a cover letter that comes back as one block is cut in two. Run it:  python -m tests.cover_letter

No model: the letters are written here.
"""

from documents.cover_letter import _parse_letter, SENTENCE_END


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    filler = "I kept the records of a busy office in order and answered questions from staff every day."
    first = f"{filler} {filler}"
    worked = "At MGM Blendwell Corp. as a developer I built the tools that replaced paper forms."
    second = f"{filler} I would like to do the same for you."
    check("cut between sentences, not after Corp.", _parse_letter({"paragraphs": [f"{first} {worked} {second}"]}), [f"{first} {worked}", second])
    check("a letter in one string is cut the same way", _parse_letter({"letter": f"{first} {worked} {second}"}), [f"{first} {worked}", second])
    check("two paragraphs stay as they are", _parse_letter({"paragraphs": [worked, second]}), [worked, second])
    for text, wanted in [("I worked at Blendwell Corp. HR liked it. I left.", 2), ("I am in the U.S. Navy reserve. I type fast.", 2), ("I met Mr. Smith! Did it help? Yes.", 3),
                         ("I know Excel, e.g. Pivot tables. I like it.", 2), ("I worked in IT. Then I left.", 2)]:
        check(text, len(SENTENCE_END.split(text)), wanted)
    print("\nAll cover letter checks passed.")


if __name__ == "__main__":
    main()
