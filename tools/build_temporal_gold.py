"""Build a temporal gold set from the real session history (deterministic).

Why it exists: the temporal arm can only be measured on questions that name a
time. The memory store has no dated fact (0 of 29 versions carry valid_from),
so the dates come from the only real clock the person left: the timestamp of
each message. The set is built once and frozen; every rule below is fixed
before any result is seen.

Rule (fixed, reproducible):
  1. Read every user message of ~/.hermes/state.db (read only).
  2. Clean it: drop fenced code, inline code, URLs, file paths, attachment
     markers and compaction headers; collapse whitespace; keep the first
     sentence. Keep it only if 80 <= len <= 400 and it has a letter.
  3. Its date is the message day in Europe/Kiev (UTC+2), as the user saw it.
  4. Days newest first. For the first DAYS days, the target is the kept
     message with the smallest id.
  5. Distractors: the kept message with the smallest id of the days at
     positions +1, +2, +5, +10 in that list (wrapped), each with its own date.
  6. Four questions per case, the target never quoted whole:
       lexical       -- the first three content words + the date (the floor)
       partial       -- the longest word only + the date
       summary       -- the date alone, Russian ("что обсуждали <дата>?")
       cross_lingual -- the date alone, English ("what did we discuss on <date>?")
  7. Invariant before writing: exactly one fact of the case falls in the
     window the question names, and it is the target. A case that breaks it is
     dropped and counted, never repaired.

Usage: python3 tools/build_temporal_gold.py [--days 10] [--db PATH] [--out PATH]
The output holds real user text: keep it in the private memory fixtures, never
in the repository.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

STATE_DB = Path("~/.hermes/state.db").expanduser()
OUT = Path("~/.hermes/memory/fixtures/gold_temporal.jsonl").expanduser()
KIEV = timedelta(hours=2)

_RE_FENCE = re.compile(r"```.*?(```|$)", re.S)
_RE_CODE = re.compile(r"`[^`]*`")
_RE_URL = re.compile(r"https?://\S+|www\.\S+")
_RE_PATH = re.compile(r"(?<![\w])~?/[\w.@+-]+(?:/[\w.@+-]+)+")
_RE_ATTACH = re.compile(r"@file:\S+|\[CONTEXT COMPACTION[^\]]*\]|--- Attached Context ---")
_RE_SPACE = re.compile(r"\s+")
_RE_SENT = re.compile(r"(?<=[.!?])\s+")
_RE_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
_RE_SYS = re.compile(r"^\[(?:IMPORTANT|CONTEXT|SYSTEM)|^\[[A-Z]|^Cronjob Response:|^CONTEXT:|^You are annotator"
                     r"|job_id|exit code|Traceback|^Warning:|^Hosted agent|^\[System", re.IGNORECASE)
# Anything shaped like a credential is replaced before the text can reach a fixture, even a private one.
_RE_SECRET = re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9._-]{4,}|\bgh[pousr]_[A-Za-z0-9]{8,}|\bxox[abpsr]-[A-Za-z0-9-]{8,}"
                        r"|\bAKIA[0-9A-Z]{12,}|\bAIza[0-9A-Za-z_-]{20,}")
_RE_WORD = re.compile(r"[^\W\d_]{4,}", re.UNICODE)
_STOP = frozenset("""
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне
было вот от меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до
вас нибудь опять уж вам ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя их
чем была сам чтоб без будто чего раз тоже себе под будет ж тогда кто этот того потому этого какой
совсем ним здесь этом один почти мой тем чтобы нее сейчас были куда зачем всех никогда можно при
наконец два об другой хоть после над больше тот через эти нас про всего них какая много разве
сказал три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более всегда
конечно всю между это который которые нужно можно делать сделать файл файлы путь
the and for that with this from have not are was were you your what when where which how can
will would should could into out about after before over under only just also very much many
сегодня вчера завтра послезавтра позавчера теперь потом сначала снова опять
today yesterday tomorrow now then again
""".split())


def clean(text: str) -> str:
    text = _RE_FENCE.sub(" ", text)
    text = _RE_CODE.sub(" ", text)
    text = _RE_URL.sub(" ", text)
    text = _RE_ATTACH.sub(" ", text)
    text = _RE_PATH.sub(" ", text)
    text = _RE_SPACE.sub(" ", text).strip()
    text = _RE_SECRET.sub("[redacted]", text)
    if _RE_SYS.search(text):
        return ""
    first = _RE_SENT.split(text, maxsplit=1)[0].strip()
    return first if 80 <= len(first) <= 400 and _RE_LETTER.search(first) else ""


def day_of(ts: float) -> str:
    return (datetime(1970, 1, 1) + timedelta(seconds=ts) + KIEV).date().isoformat()


def read_messages(db: Path) -> dict[str, list[tuple[int, str]]]:
    """day -> [(id, text)] kept messages, oldest id first."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT id, timestamp, content FROM messages "
                           "WHERE role = 'user' AND content IS NOT NULL ORDER BY id")
        days: dict[str, list[tuple[int, str]]] = {}
        for mid, ts, content in rows:
            text = clean(content)
            if text:
                days.setdefault(day_of(ts), []).append((int(mid), text))
        return days
    finally:
        con.close()


def content_words(text: str) -> list[str]:
    return [w for w in _RE_WORD.findall(text) if w.lower() not in _STOP]


def window_of(q: str) -> tuple[str, str]:
    """The window the question names: the ISO date it carries."""
    m = re.search(r"\d{4}-\d{2}-\d{2}", q)
    if not m:
        raise SystemExit(f"question without a date: {q!r}")
    return m.group(0), m.group(0)


def inside(day: str, window: tuple[str, str]) -> bool:
    start, end = window
    return start <= day <= end


def questions(text: str, day: str) -> dict[str, str]:
    words = content_words(text)
    first3 = " ".join(words[:3]) or words[:1][0] or text.split()[0]
    longest = max(words, key=len) if words else text.split()[0]
    return {
        "lexical": f"Что известно про {first3} на {day}?",
        "partial": f"Что было про {longest} на {day}?",
        "summary": f"Что обсуждали {day}?",
        "cross_lingual": f"What did we discuss on {day}?",
    }


def build(days: int, db: Path = STATE_DB) -> tuple[list[dict], dict]:
    per_day = read_messages(db)
    order = sorted(per_day, reverse=True)
    if len(order) < days + 2:
        raise SystemExit(f"only {len(order)} days of kept messages: not enough for {days} cases")
    cases, dropped = [], 0
    offsets = (1, 2, 5, 10)
    for i in range(min(days, len(order))):
        day = order[i]
        mid, text = min(per_day[day])
        facts = [{"key": "t", "text": text, "date": day}]
        used = {day}
        for off in offsets:
            other = order[(i + off) % len(order)]
            if other in used:
                continue
            used.add(other)
            oid, otext = min(per_day[other])
            facts.append({"key": f"d{off}", "text": otext, "date": other})
        for kind, q in questions(text, day).items():
            window = window_of(q)
            hits = [f["key"] for f in facts if inside(f["date"], window)]
            if hits != ["t"]:
                dropped += 1
                continue
            cases.append({"qid": f"{day}-{kind}", "lang": "ru" if kind != "cross_lingual" else "en",
                          "kind": kind, "q": q, "facts": facts, "target": "t"})
    stats = {"days": len(order), "kept_messages": sum(len(v) for v in per_day.values()),
             "targets": min(days, len(order)), "cases": len(cases), "dropped": dropped,
             "kinds": sorted({c["kind"] for c in cases})}
    return cases, stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=10, help="target days, newest first (default 10)")
    ap.add_argument("--db", default=str(STATE_DB), help="Hermes session database, read only")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args(argv)
    cases, stats = build(args.days, Path(args.db).expanduser())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        for case in cases:
            fh.write(json.dumps(case, ensure_ascii=False) + "\n")
    print(json.dumps({**stats, "out": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
