"""Multi-strategy recall: rank fusion and the time window a query names.

Two ideas borrowed from Hindsight (arXiv 2512.12818):

* ``recall`` runs its retrievals in parallel and merges them by *rank* (Reciprocal
  Rank Fusion), not by raw score: the arms score on scales that are not comparable,
  but a fact two arms agree on should outrank one that a single arm liked a lot.
* a time expression in the query is a retrieval arm of its own, not a filter applied
  after the fact ("what did we do in 2024?" must reach the 2024 memories).

Both are pure functions so the ranking code stays testable without a store.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

RRF_K = 60  # the smoothing constant of the RRF paper: a rank-1 hit is worth 1/61, not 1


def rrf(rankings: list[list[int]], k: int = RRF_K) -> dict[int, float]:
    """Reciprocal Rank Fusion: ``score(d) = Σ 1 / (k + rank_i(d))`` over the arms that hold *d*.

    *rankings*: one ranked list of fact ids per arm, best first. An id repeated
    inside one arm counts once (its best rank): a store bug must not let an arm
    vote twice for the same fact.
    """
    scores: dict[int, float] = {}
    for ranking in rankings:
        seen: set[int] = set()
        rank = 0
        for fact_id in ranking:
            fid = int(fact_id)
            if fid in seen:
                continue
            seen.add(fid)
            rank += 1  # a repeated id counts once, at its best rank, and does not spend the next one
            scores[fid] = scores.get(fid, 0.0) + 1.0 / (k + rank)
    return scores


# --- the time a query names -------------------------------------------------------------------------------------

_MONTHS: dict[str, int] = {}
for _n, _forms in enumerate(
    (("январь", "января", "январе", "январём", "январем", "january", "jan"),
     ("февраль", "февраля", "феврале", "февралём", "февралем", "february", "feb"),
     ("март", "марта", "марте", "мартом", "march", "mar"),
     ("апрель", "апреля", "апреле", "апрелем", "april", "apr"),
     ("май", "мая", "мае", "маем", "may"),
     ("июнь", "июня", "июне", "июнем", "june", "jun"),
     ("июль", "июля", "июле", "июлем", "july", "jul"),
     ("август", "августа", "августе", "августом", "august", "aug"),
     ("сентябрь", "сентября", "сентябре", "сентябрём", "сентябрем", "september", "sep"),
     ("октябрь", "октября", "октябре", "октябрём", "октябрем", "october", "oct"),
     ("ноябрь", "ноября", "ноябре", "ноябрём", "ноябрем", "november", "nov"),
     ("декабрь", "декабря", "декабре", "декабрём", "декабрем", "december", "dec")),
    1,
):
    for _form in _forms:
        _MONTHS[_form] = _n

_SEASONS = {
    # season -> canonical name; winter spans the year boundary
    "зима": "winter", "зимой": "winter", "зимы": "winter", "зиму": "winter", "winter": "winter",
    "весна": "spring", "весной": "spring", "весны": "spring", "весну": "spring", "spring": "spring",
    "лето": "summer", "летом": "summer", "лета": "summer", "summer": "summer",
    "осень": "autumn", "осенью": "autumn", "осени": "autumn", "autumn": "autumn", "fall": "autumn",
}
_SEASON_MONTHS = {"winter": (12, 2), "spring": (3, 5), "summer": (6, 8), "autumn": (9, 11)}

_WORD = r"(?<![\w-])(?P<w>{})\b"
_RE_MONTH = re.compile(_WORD.format("|".join(sorted(_MONTHS, key=len, reverse=True))), re.IGNORECASE)
_RE_SEASON = re.compile(_WORD.format("|".join(sorted(_SEASONS, key=len, reverse=True))), re.IGNORECASE)
_RE_YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_RE_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
# "в 2024", "in 2024", "март 2024", "spring 2024": the year belongs to the period named next to it
_RE_YEAR_AFTER = re.compile(r"\s*(?:году|год|г\.)?\s*((?:19|20)\d{2})(?!\d)")
_RE_YEAR_BEFORE = re.compile(r"((?:19|20)\d{2})\s*(?:году|год)?\s*$")
# A direction word right before the period: "до 2024", "после марта", "before spring"
_RE_DIRECTION = re.compile(r"(?<![\w-])(до|before|until|после|after|since|с)\s*$", re.IGNORECASE)
_BEFORE = {"до", "before", "until"}
_RE_LAST = re.compile(r"(?<![\w-])(прошл\w*|last)\s*$", re.IGNORECASE)
_RE_THIS = re.compile(r"(?<![\w-])(эт\w*|нынешн\w*|this|current)\s*$", re.IGNORECASE)
_RE_LAST_YEAR = re.compile(r"(?<![\w-])(?:в\s+)?(?:прошл\w*\s+год\w*|last\s+year)", re.IGNORECASE)
_RE_THIS_YEAR = re.compile(r"(?<![\w-])(?:в\s+)?(?:эт\w*\s+год\w*|нынешн\w*\s+год\w*|this\s+year|current\s+year)",
                           re.IGNORECASE)


def _month_span(month: int, year: int) -> tuple[date, date]:
    first = date(year, month, 1)
    last = date(year, 12, 31) if month == 12 else date(year, month + 1, 1) - timedelta(days=1)
    return first, last


def _season_span(season: str, year: int) -> tuple[date, date]:
    first_month, last_month = _SEASON_MONTHS[season]
    if season == "winter":  # December of *year* through February of the next
        return date(year, 12, 1), date(year + 1, 2, calendar.monthrange(year + 1, 2)[1])
    return _month_span(first_month, year)[0], _month_span(last_month, year)[1]


def _directed(text: str, start: int, span: tuple[date, date]) -> tuple[str | None, str | None]:
    """The span, opened on one side when a direction word precedes it ("до 2024" → (None, 2024-12-31))."""
    first, last = span
    m = _RE_DIRECTION.search(text[:start])
    if m and m.group(1).lower() in _BEFORE:
        return None, last.isoformat()
    if m:  # after / since
        return first.isoformat(), None
    return first.isoformat(), last.isoformat()


def _english_ok(text: str, m: re.Match, year: int | None, relative: bool) -> bool:
    """A bare English month/season word is also an ordinary word ("may be", "march on", "fall").

    Russian forms have no such homographs in this list, so only English needs a guard:
    accept the match when it is capitalized, next to a year, or qualified by last/this.
    """
    word = m.group("w")
    if not word.isascii() or word[:1].isupper():
        return True
    return year is not None or relative


def time_window(query: str, today: date | None = None) -> tuple[str | None, str | None] | None:
    """The window a query names as ISO day bounds, or None when it names no time.

    Supported, in the languages the store actually holds (Russian and English):
    an ISO date, a year (with or without a month or season, before or after it),
    "прошлой весной" / "last spring", "в этом году" / "this year". A month or
    season without a year is the most recent one that has already started.
    An open side is None: "до 2024" is (None, "2024-12-31").
    """
    today = today or date.today()
    text = query or ""

    iso = _RE_ISO.search(text)
    if iso:
        try:
            day = date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            day = None
        if day is not None:
            return _directed(text, iso.start(), (day, day))

    year_m = _RE_YEAR.search(text)
    month_m = _RE_MONTH.search(text)
    season_m = _RE_SEASON.search(text)

    # the nearest period mention wins: a month/season before a stray year is the period asked about
    mentions = [m for m in (month_m, season_m) if m is not None]
    mention = min(mentions, key=lambda m: m.start()) if mentions else None
    year = int(year_m.group(1)) if year_m else None

    if mention is not None:
        after = _RE_YEAR_AFTER.match(text, mention.end())
        before = _RE_YEAR_BEFORE.search(text, 0, mention.start())
        if after:
            year = int(after.group(1))
        elif before:
            year = int(before.group(1))
        prefix = text[:mention.start()]
        last_q, this_q = _RE_LAST.search(prefix), _RE_THIS.search(prefix)
        if not _english_ok(text, mention, year, bool(last_q or this_q)):
            return None
        if mention is month_m:
            month = _MONTHS[mention.group("w").lower()]
            if year is None:
                year = today.year if month <= today.month else today.year - 1
            return _directed(text, mention.start(), _month_span(month, year))
        season = _SEASONS[mention.group("w").lower()]
        if year is None:
            if last_q:
                year = today.year - 1
            elif this_q:
                year = today.year
            elif _season_span(season, today.year)[0] <= today:
                year = today.year
            else:
                year = today.year - 1
        return _directed(text, mention.start(), _season_span(season, year))

    if year is not None and year_m is not None:
        return _directed(text, year_m.start(), (date(year, 1, 1), date(year, 12, 31)))

    if _RE_LAST_YEAR.search(text):
        return (date(today.year - 1, 1, 1).isoformat(), date(today.year - 1, 12, 31).isoformat())
    if _RE_THIS_YEAR.search(text):
        return (date(today.year, 1, 1).isoformat(), date(today.year, 12, 31).isoformat())
    return None


__all__ = ["RRF_K", "rrf", "time_window"]
