"""Heuristics over Czech homework texts from EduPage.

Homework is never solved here: it only hints what a weak subject is
currently covering, or announces a test.
"""

from __future__ import annotations

import re
from datetime import date

_CHANGED_PREFIX = re.compile(r"^\s*Změněné:\s*", re.IGNORECASE)
_EXAM_WORD = re.compile(r"\b(test\w*|písemk\w*|prověrk\w*|diktát\w*)\b", re.IGNORECASE)
_DATE_IN_TEXT = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.")
_WORD = re.compile(r"\w+")
# A date in the text further ahead than this is more likely page/exercise numbers.
_MAX_TEXT_DATE_AHEAD_DAYS = 60

# Words that only point at exercises/workbooks or at a day, not at a topic.
_NOISE = {
    "ps", "uč", "uc", "učebnice", "str", "strana", "strany", "prac", "pracovní",
    "sešit", "sešitu", "sešitě", "sešity", "dokončit", "dokončení", "dokonči",
    "dodělat", "dodělej", "cvičení", "cv", "příklad", "příklady", "příkladů",
    "doplnit", "doplň", "vypracovat", "vypracujte", "vypracuj", "na", "do", "a",
    "i", "ii", "iii", "z", "ze", "v", "ve", "pondělí", "úterý", "středa", "středu",
    "čtvrtek", "pátek", "zítra",
    "s", "č", "list", "listu", "úkol", "úloha", "úlohy", "otázky", "otázek",
    "učebnici", "přečíst", "přečti", "napsat", "napiš", "odpovědět", "odpověz",
    "opsat", "opiš", "wb", "sb", "p", "ex", "page", "pages", "exercise",
    "exercises", "workbook", "student", "book",
}


def clean_text(text: str) -> str:
    return _CHANGED_PREFIX.sub("", text).strip()


def topic_from_homework(text: str) -> str | None:
    """The homework text if it names a topic; None if it only lists exercises."""
    cleaned = clean_text(text)
    words = [
        w for w in _WORD.findall(cleaned)
        if not any(ch.isdigit() for ch in w) and w.lower() not in _NOISE
    ]
    return cleaned if words else None


def _date_from_text(text: str, assigned: date) -> date | None:
    m = _DATE_IN_TEXT.search(text)
    if not m:
        return None
    day, month = int(m[1]), int(m[2])
    try:
        when = date(assigned.year, month, day)
    except ValueError:
        return None
    if when < assigned:
        try:
            when = date(assigned.year + 1, month, day)
        except ValueError:
            return None
    if (when - assigned).days > _MAX_TEXT_DATE_AHEAD_DAYS:
        return None
    return when


def exam_from_homework(
    text: str, due: date | None, assigned: date
) -> tuple[str, date] | None:
    """(title, exam date) if the homework announces a test, else None."""
    cleaned = clean_text(text)
    if not _EXAM_WORD.search(cleaned):
        return None
    when = _date_from_text(cleaned, assigned) or due
    if when is None:
        return None
    return cleaned, when
