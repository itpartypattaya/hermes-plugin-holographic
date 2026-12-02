"""Word stems in the probe's rows and the pair gate (plan П12б, 2026-12-02).

Without `snowballstemmer` the plugin compares words exactly (text._STEMMERS is empty), so a probe run measures a
different plugin than the one users run — and nothing in the rows said so: the first four П12 runs went that way and were
thrown out only because the journal noticed. Requirement:

- every probe row records the stemming its run had: `stems` is "snowballstemmer <version>" when the plugin loaded its
  stemmers and "off" when it did not (text._STEMMERS empty);
- tools/mcnemar_gate.py (every --pair, they share `_paired`) refuses a pair whose rows differ in it, and rows that ran
  without stems;
- rows written before the stamp carry no field: refused by default with a message naming --unstamped-stems; with that
  flag they are compared and the report says the stems were not recorded. A pair mixing stamped and unstamped rows is
  refused even with the flag.

The gate fixtures are the committed probe rows themselves (results/), so the row format is the production one."""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("mcnemar_gate_stems", _REPO / "tools" / "mcnemar_gate.py")
assert _spec and _spec.loader
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

sys.path.insert(0, str(_REPO / "tools"))
import provenance_probe as pp  # noqa: E402

STEMS = "snowballstemmer 3.1.1"

_KW = _REPO / "results" / "2026-12-keywords-ru" / "after-a"
KEYWORDS = [f"provenance_{s}{arm}_off.jsonl" for s in ("contrast_ru", "household_test", "multi") for arm in ("", "_kwall")]
_ET = _REPO / "results" / "issue95"
EMBED_TEXT = [f"provenance_contrast_ru_kwhalf95_et{arm}_on.jsonl" for arm in ("content", "content-keywords")]
MARGIN = [f"provenance_contrast_en_m{m}_on.jsonl" for m in ("0.5", "0.65")]  # one commit, 3eb1099
_CHECK = _REPO / "results" / "issue121"
CHECK = [f"provenance_contrast_ru_c{c}_on.jsonl" for c in ("off", "0.5")]


def _copy(src: Path, names, tmp_path, stamp=lambda name, row: STEMS) -> list[str]:
    """The committed rows of *names*, each row given stems = stamp(name, row) (the field dropped when it gives None)."""
    out = []
    for name in names:
        rows = [json.loads(line) for line in (src / name).read_text(encoding="utf-8").splitlines() if line.strip()]
        for r in rows:
            assert "stems" not in r  # committed before the stamp
            s = stamp(name, r)
            if s is not None:
                r["stems"] = s
        dst = tmp_path / name
        dst.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        out.append(str(dst))
    return out


def _run(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["mcnemar_gate.py", *argv])
    gate.main()


# --- the probe stamps its rows ---


def _stub_run(set_name, modes, emb, endpoint, extra=None):
    return [{"set": set_name, "lang": set_name, "qid": "p0q0", "split": "all", "kind": "real", "q": "query",
             "keys": ["t"], "targets": ["t"], "hit": True, "hit5": True, "wrong": False, "sources": {"1": ["words"]},
             "miss_cls": "-", "mode": modes[0], "emb": emb, "out_n": 1}]


def test_probe_rows_record_the_stemmer_the_run_had(monkeypatch, tmp_path):
    from hermes_plugin_holographic import text
    assert text._STEMMERS, "the suite runs with snowballstemmer (see the test command)"
    monkeypatch.setattr(pp, "run_contrast", _stub_run)
    rows = pp.main(["--set", "contrast_en", "--modes", "off", "--out", str(tmp_path)])
    expected = f"snowballstemmer {importlib.metadata.version('snowballstemmer')}"
    assert rows[0]["stems"] == expected
    written = json.loads((tmp_path / "provenance_contrast_en_off.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert written["stems"] == expected


def test_probe_rows_say_when_the_run_had_no_stems(monkeypatch, tmp_path, capsys):
    """The plugin without snowballstemmer: text._STEMMERS is empty (text.py, the ImportError branch)."""
    from hermes_plugin_holographic import text
    monkeypatch.setattr(text, "_STEMMERS", {})
    monkeypatch.setattr(pp, "run_contrast", _stub_run)
    rows = pp.main(["--set", "contrast_en", "--modes", "off", "--out", str(tmp_path)])
    assert rows[0]["stems"] == "off"
    assert "no word stems" in capsys.readouterr().out


# --- the gate: stamped rows ---


def test_stamped_rows_give_the_committed_verdict(monkeypatch, tmp_path, capsys):
    _run(monkeypatch, "--pair", "keywords", *_copy(_KW, KEYWORDS, tmp_path))
    out = capsys.readouterr().out
    assert "confusion rows: added 2 - removed 0" in out and "=> harm FOUND on these files" in out
    assert "snowballstemmer 3.1.1" in out


def test_arms_with_different_stems_are_refused(monkeypatch, tmp_path):
    files = _copy(_KW, KEYWORDS, tmp_path, lambda name, r: "snowballstemmer 2.2.0" if "_kwall" in name else STEMS)
    with pytest.raises(SystemExit, match="mixed runs — stems"):
        _run(monkeypatch, "--pair", "keywords", *files)


def test_rows_without_stems_are_refused(monkeypatch, tmp_path):
    files = _copy(_KW, KEYWORDS, tmp_path, lambda name, r: "off")  # both arms alike: the pair itself is consistent
    with pytest.raises(SystemExit, match="without word stems"):
        _run(monkeypatch, "--pair", "keywords", *files)


# --- the gate: rows written before the stamp ---


def test_unstamped_rows_are_refused_with_the_way_out(monkeypatch, tmp_path):
    files = [str(_KW / n) for n in KEYWORDS]  # the committed files as they are
    with pytest.raises(SystemExit, match="stems not recorded.*--unstamped-stems"):
        _run(monkeypatch, "--pair", "keywords", *files)


def test_the_flag_reads_committed_rows_and_says_so(monkeypatch, tmp_path, capsys):
    files = [str(_KW / n) for n in KEYWORDS]
    _run(monkeypatch, "--pair", "keywords", "--unstamped-stems", *files)
    out = capsys.readouterr().out
    assert "stems: not recorded" in out
    assert "confusion rows: added 2 - removed 0" in out and "=> harm FOUND on these files" in out


def test_stamped_and_unstamped_rows_do_not_mix_even_with_the_flag(monkeypatch, tmp_path):
    files = _copy(_KW, KEYWORDS, tmp_path, lambda name, r: STEMS if "_kwall" in name else None)
    with pytest.raises(SystemExit, match="mixed runs — stems"):
        _run(monkeypatch, "--pair", "keywords", "--unstamped-stems", *files)


# --- the same check for every pair ---


@pytest.mark.parametrize("pair,src,names", [("embed_text", _ET, EMBED_TEXT), ("margin", _REPO / "results", MARGIN),
                                            ("check_margin", _CHECK, CHECK)])
def test_every_pair_checks_the_stems(monkeypatch, tmp_path, capsys, pair, src, names):
    _run(monkeypatch, "--pair", pair, *_copy(src, names, _mk(tmp_path / "ok")))
    assert "snowballstemmer 3.1.1" in capsys.readouterr().out
    differ = _copy(src, names, _mk(tmp_path / "differ"),
                   lambda name, r: "snowballstemmer 2.2.0" if name == names[1] else STEMS)
    with pytest.raises(SystemExit, match="mixed runs — stems"):
        _run(monkeypatch, "--pair", pair, *differ)
    with pytest.raises(SystemExit, match="stems not recorded.*--unstamped-stems"):
        _run(monkeypatch, "--pair", pair, *[str(src / n) for n in names])
    _run(monkeypatch, "--pair", pair, "--unstamped-stems", *[str(src / n) for n in names])
    assert "stems: not recorded" in capsys.readouterr().out


def _mk(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_the_margin_pair_alias_takes_the_flag_too(monkeypatch, tmp_path, capsys):
    """`--margin-pair` is documented as the same as `--pair margin` (module docstring, README): it refuses unstamped
    rows with the hint of --unstamped-stems, so it must accept that flag (Codex review of PR #174)."""
    files = [str(_REPO / "results" / n) for n in MARGIN]
    with pytest.raises(SystemExit, match="stems not recorded.*--unstamped-stems"):
        _run(monkeypatch, "--margin-pair", *files)
    _run(monkeypatch, "--margin-pair", "--unstamped-stems", *files)
    assert "stems: not recorded" in capsys.readouterr().out
