"""Relative day words in a fact's text, made absolute when the agent stores it (0.32.0, absolute_dates).

"The meeting is tomorrow at 10:00" stored on 2026-11-27 reads, a month later, as a meeting that is always tomorrow.
The word stays and the day follows it: "tomorrow (2026-11-28)". Only words that name one day whatever the sentence
says around them; "in 3 days" (after what?), weekdays ("on Friday": which one?), "next week" and months are left as
they are. Nothing inside quotes, inline code or a URL changes, and a word already followed by a date is left alone,
so storing the same text again adds nothing.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from itertools import combinations

# (phrase, offset in days); the longer phrases first, so "the day after tomorrow" is not read as "tomorrow"
_WORDS = (
    (r"the day after tomorrow", 2), (r"the day before yesterday", -2),
    (r"day after tomorrow", 2), (r"day before yesterday", -2),  # said without the article (review of #144)
    (r"tomorrow", 1), (r"yesterday", -1), (r"today", 0), (r"tonight", 0),
    (r"послезавтра", 2), (r"позавчера", -2), (r"завтра", 1), (r"вчера", -1), (r"сегодня", 0),
)
_ISO = r"\d{4}-\d{2}-\d{2}"
# "day after tomorrow" without "the" names its day at the start of a clause and after these words. After any other word
# "day" may be counted or described ("one more day after tomorrow", "a sick day before yesterday"), so nothing is
# added: a wrong day is worse than none.
_LEAD = frozenset(
    "and or but then so by until till since from for on is are was were be due only just "
    "arrive arrives arrived leaves left come comes came goes went met starts started ends ended returned moved "
    "happen happens happened".split())  # not leave, start, move...: "a leave day", "the start day"
# Not part of a longer word ("сегодняшний", "todays"), not a possessive ("today's", "today’s": the day would split
# the phrase), not already followed by a date ("tomorrow (2026-11-28)", "tomorrow 2026-11-28").
_RE_DAY = re.compile(
    # spaces, tabs and no-break spaces inside a phrase, not a line break: "the day after\n\nTomorrow we return"
    r"(?<![\w-])(" + "|".join(w.replace(" ", "[ \t\u00a0]+") for w, _ in _WORDS) + r")(?![\w-])(?!['’]s\b)(?!\s*\(?" + _ISO + ")",
    re.IGNORECASE)
_RE_DATED = re.compile(r"(?<![\w-])(" + "|".join(w.replace(" ", "[ \t\u00a0]+") for w, _ in _WORDS) + r") \(" + _ISO + r"\)",
                       re.IGNORECASE)
_OFFSETS = {w.lower(): d for w, d in _WORDS}
# Spans the text quotes rather than says: «…», "…", “…”, „…“, `…`, and URLs
_RE_KEEP = re.compile(r"«[^»]*»|\"[^\"]*\"|“[^”]*”|„[^“”]*[“”]|`[^`]*`|https?://\S+|www\.\S+", re.IGNORECASE)


def _leads(before: str) -> bool:
    """Does the text before "day after tomorrow" let it name a day (_LEAD)?"""
    words = before[-40:].split()
    return not words or words[-1][-1] in ".,;:!?()—–" or words[-1].lower() in _LEAD


def absolutize(text: str, today: date | None) -> tuple[str, list[str]]:
    """(*text* with the day after each relative day word, what was added as "tomorrow → 2026-11-28"). *today*: the
    person's day (None: not known, nothing is added)."""
    if today is None or not text:
        return text, []
    kept = [m.span() for m in _RE_KEEP.finditer(text)]
    added: list[str] = []

    def day(m: re.Match) -> str:
        if any(start <= m.start() < end for start, end in kept):
            return m.group(0)
        word = m.group(1)
        if word[:3].lower() == "day" and not _leads(text[:m.start()]):
            return m.group(0)
        iso = (today + timedelta(days=_OFFSETS[re.sub(r"\s+", " ", word.lower())])).isoformat()
        added.append(f"{word} → {iso}")
        return f"{word} ({iso})"

    return _RE_DAY.sub(day, text), added


def undated_forms(text: str) -> set[str]:
    """What may have been said before absolutize put its days in: *text* with every choice of the days in its form,
    "tomorrow (2026-11-28)", taken out, itself included. A person may write a day in that form too, and nothing tells
    theirs from an added one (review 2026-12-22). Past _MAX_DATED of them only all or none are taken out."""
    text = text or ""
    dated = [m.span() for m in _RE_DATED.finditer(text)]
    sizes = range(len(dated) + 1) if len(dated) <= _MAX_DATED else (0, len(dated))
    forms = set()
    for size in sizes:
        for gone in combinations(dated, size):
            form = text
            for start, end in reversed(gone):
                form = form[:start] + form[start:end].rpartition(" (")[0] + form[end:]
            forms.add(form)
    return forms


_MAX_DATED = 6  # 64 forms


__all__ = ["absolutize", "undated_forms"]
