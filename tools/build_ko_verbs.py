"""Build ko_verbs.tsv.gz from mecab-ko-dic (Apache-2.0): what text.py needs to tell that 마셔요, 마신다 and 마시는 are one
verb (마시다), and that 의자 or 보고서 is none.

    py -3.12 -I tools/build_ko_verbs.py <directory with the dictionary's CSV files> <ko_verbs.tsv.gz> <commit>

Read: VV.csv, VA.csv (verbs, adjectives), Inflect.csv (contracted forms: 마셔 = 마시 + 어), EC / EF / EP / ETM / ETN.csv
(endings), J.csv (particles) and the files of WORDS (nouns, pronouns, adverbs …) for the words below. Entries written in whole syllables only: the
bare letters (ㄴ다) are inside the contracted forms already.

Format (UTF-8, gzip), one entry a line, "#" comments:
  =<stem>                 a stem, which an ending has to follow
  <form>TAB<stems>        a contracted form, with the stems it may be of; "-" before a stem: an ending has to follow (마셨)
  ~<ending>               an ending a word may end with; "-" after it: another has to follow (었), "+" both
  !<word><marks>          a noun, an adverb … that also reads as a verb form and is likelier the noun by the dictionary's
                          own word costs: "=" alone (보고서: 보 + 고서), "+" with a particle (다리를, 날씨예요), "*" with one that
                          is a verb ending as well (날씨는, 날씨고)
A form the stems and endings already spell is dropped."""
import csv
import gzip
import importlib.util
import sys
from collections import Counter, defaultdict
from pathlib import Path

src, dst, commit = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("ko_build", root / "__init__.py", submodule_search_locations=[str(root)])
sys.modules["ko_build"] = importlib.util.module_from_spec(spec)  # text.py only: the package itself needs Hermes
text = importlib.import_module("ko_build.text")
WORDS = ("NNG", "NNP", "NP", "NR", "MM", "MAG", "MAJ", "IC", "Foreign", "Place", "Place-station")
# nouns, pronouns, numerals, determiners, adverbs, conjunctions, interjections, loanwords (피자, 카드), places (서울)
BARE_COST = 1000  # what a bare ㄴ / ㄹ / ㅁ / ㅂ ending costs, about the cheapest of the written ones
# How much cheaper a rare noun has to be than the verb form: the dictionary gives every noun it hardly saw 2,500 to 4,000
# (마시, 사요, 산다, 마신), less than a stem with its endings; an everyday noun (보고서, 사진, 먼지) costs 500 to 2,500 and wins as
# it stands. A form made with an ending that few verbs are said with (서 + 울, 피 + 자, 자 + 바) loses to any noun.
RARE, MARGIN = 2500, 2000
COMMON = frozenset("다 는다 요 어요 아요 어 아 는 은 고 지만 면 으면 서 어서 아서 었다 았다 었어요 았어요 습니다 니다 는데 기 던 까 까요 데".split())
FINAL, OPEN = {"EC", "EF", "ETM", "ETN"}, {"EP", "VX", "VV", "VA"}


def rows(name):
    with open(src / f"{name}.csv", encoding="utf-8", newline="") as fh:
        for r in csv.reader(fh):
            if len(r) >= 12 and r[0] and all("가" <= c <= "힣" for c in r[0]):
                yield r[0], r[4].split("+"), int(r[3]), r[11]


stats = Counter()
cost: dict[tuple, int] = {}  # (kind, surface) -> its lowest word cost
starts, ends = defaultdict(set), defaultdict(set)


def cheapest(kind, surface, value):
    cost[kind, surface] = min(value, cost.get((kind, surface), value))


for name in ("VV", "VA"):
    for surface, _, value, _ in rows(name):
        starts[surface].add((surface, True))
        cheapest("start", surface, value)
for name in ("EC", "EF", "EP", "ETM", "ETN"):
    for surface, _, value, _ in rows(name):
        ends[surface].add(name == "EP")
        cheapest("end", surface, value)
for surface, tags, value, parts in rows("Inflect"):
    if tags[0] in ("VV", "VA"):
        starts[surface].add((parts.split("/")[0], tags[-1] in OPEN))
        cheapest("start", surface, value)
    elif all(t in FINAL | {"EP", "VX", "JX"} for t in tags) and tags[0] not in ("VX", "JX"):
        ends[surface].add(tags[-1] in OPEN)
        cheapest("end", surface, value)
starts = {s: {(stem, o) for stem, o in found if all("가" <= c <= "힣" for c in stem)} for s, found in starts.items()}
stems = {s for s, found in starts.items() if (s, True) in found}
for stem in stems:
    if stem.endswith("하") and len(stem) > 1:  # 일하다, 말하다: the dictionary writes 해 as a suffix of its own
        for form, follows in ((stem[:-1] + "해", False), (stem[:-1] + "했", True)):
            starts.setdefault(form, set()).add((stem, follows))
            cheapest("start", form, cost["start", stem])
stats["stems"] = sum((s, True) in found for s, found in starts.items())
stats["contracted forms read"] = sum(any(stem != s for stem, _ in found) for s, found in starts.items())


def table(chosen, nouns=frozenset()):
    return text._KoTable({s: tuple(sorted(f)) for s, f in chosen.items() if f}, {s: frozenset(f) for s, f in ends.items()}, nouns, nouns, nouns)


kept = {}
for surface in sorted(starts, key=lambda s: (len(s), s)):
    found = starts[surface]
    rest = {(stem, o) for stem, o in found if stem == surface and o}
    for stem, o in found - rest:
        if o:  # an open form has to be spelled by its parts with "another has to follow", which parse does not say
            rest.add((stem, o))
        elif stem not in text._ko_parse(surface, table_now := table({surface[:k]: kept[surface[:k]] for k in range(1, len(surface))
                                                                    if surface[:k] in kept})):
            rest.add((stem, o))
    if rest:
        kept[surface] = rest
full = table(kept)


def tail_cost(rest):
    """The cheapest one or two endings that spell *rest*; None for none."""
    if rest in ("", "요"):
        return 0
    found = [cost["end", rest]] if ("end", rest) in cost else []
    found += [cost["end", rest[:j]] + cost["end", rest[j:]] for j in range(1, len(rest))
              if ("end", rest[:j]) in cost and ("end", rest[j:]) in cost]
    return min(found, default=None)


def common(word):
    """Is *word* a verb form with an ending of COMMON, a contracted form (마셔) or one closed by ㄴ or ㄹ (마신, 추운)?"""
    for k in range(1, len(word) + 1):
        rest, last = word[k:], ord(word[k - 1]) - 0xAC00
        if (rest in COMMON or not rest and word in kept and any(not o for _, o in kept[word])) and word[:k] in starts:
            return True
        if rest in ("", "다", "데", "까", "까요") and last % 28 in (4, 8) and (
                {word[:k - 1] + chr(0xAC00 + last - last % 28 + back) for back in (0, 8)} & stems):
            return True
    return False


def verb_cost(word):
    """The cheapest reading of *word* as a form and its endings, by word costs alone; None for none."""
    found = []
    for k in range(1, len(word) + 1):
        tail = tail_cost(word[k:])
        if tail is None:
            continue
        if ("start", word[:k]) in cost:
            found.append(cost["start", word[:k]] + tail)
        final = (ord(word[k - 1]) - 0xAC00) % 28
        for back in (final, final - 8) if final in text._KO_BARE else ():
            stem = word[:k - 1] + chr(ord(word[k - 1]) - back)
            if ("start", stem) in cost:
                found.append(cost["start", stem] + BARE_COST + tail)
    return min(found, default=None)


nouns = defaultdict(set)  # word -> its marks (see above)
particles = dict.fromkeys(text._KO_PARTICLES | text._KO_TOPICS, 1500)  # one the dictionary writes in two parts (이에요)
for surface, _, value, _ in rows("J"):
    if surface in particles:
        particles[surface] = min(value, particles[surface])


def words():
    """Every word that is no verb form, with its cost; «우린» (우리 + ㄴ) is in the file of contracted forms."""
    for name in WORDS:
        for surface, _, value, _ in rows(name):
            yield surface, value
    for surface, tags, value, _ in rows("Inflect"):
        if tags[0] in ("NP", "NNG", "NNB") and tags[-1] in ("JX", "JKS", "JKO", "JKB"):
            yield surface, value


def may_parse(word):
    """Does some beginning of *word* open a verb form? Most nouns do not, whatever follows them."""
    return any(word[:k] in kept or (ord(word[k - 1]) - 0xAC00) % 28 in text._KO_BARE and any(
        word[:k - 1] + chr(ord(word[k - 1]) - (ord(word[k - 1]) - 0xAC00) % 28 + back) in stems for back in (0, 8))
        for k in range(1, len(word) + 1))
for surface, value in words():
    if not may_parse(surface):
        continue
    marks, lost = Counter(), Counter()
    for particle, extra in (("", 0), *particles.items()):
        word = surface + particle
        mark = "=" if not particle else "*" if particle in text._KO_TOPICS else "+"
        # an ending-like particle (날씨고, 써고) after a word of one syllable or a rare one tells nothing
        if len(word) < 2 or mark == "*" and (len(surface) == 1 or value > RARE) or not text._ko_parse(word, full):
            continue
        verb = verb_cost(word)
        # an everyday noun as it stands is that noun; with a particle, and a rare one, the costs decide
        won = verb is None or not particle and value <= RARE or (
            value + extra + (MARGIN if value > RARE and common(word) else 0) < verb)
        (marks if won else lost)[mark] += 1
    # the noun in most forms of the group, a rare one in all of them («만나», manna, in none: 만나고 and 만나는 are of 만나다)
    kinds = {mark for mark in marks if marks[mark] > lost[mark] and (value <= RARE or not lost[mark])}
    if kinds:
        nouns[surface] |= kinds
stats["nouns and adverbs that read as a verb form"] = len(nouns)
lines = [f"# mecab-ko-dic 2.1.1-20180720 (lindera/mecab-ko-dic {commit}), Apache-2.0; tools/build_ko_verbs.py"]
for surface, found in sorted(kept.items()):
    if (surface, True) in found:
        lines.append(f"={surface}")
    others = sorted(("-" if o else "") + stem for stem, o in found if (stem, o) != (surface, True))
    if others:
        lines.append(f"{surface}\t{' '.join(others)}")
lines += [f"~{s}{'+' if len(f) == 2 else '-' if True in f else ''}" for s, f in sorted(ends.items())]
lines += [f"!{w}{''.join(sorted(marks))}" for w, marks in sorted(nouns.items())]
data = ("\n".join(lines) + "\n").encode("utf-8")
with open(dst, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as gz:  # reproducible
    gz.write(data)
stats["lines"], stats["bytes"] = len(lines), dst.stat().st_size
for key, value in stats.items():
    print(f"{key}: {value}")
