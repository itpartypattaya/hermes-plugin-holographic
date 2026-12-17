"""Korean verb forms in search and recall, with and without ko_verbs.tsv.gz (results/2026-12-ko-verbs/README.md).

    HERMES_AGENT_REPO=<hermes-agent> python -X utf8 tools/ko_verbs_probe.py results/2026-12-ko-verbs/set.json dev|test [-v]

A store of the set's facts, no embeddings. form: the fact is the first / among the five first of FactRetriever.search,
and stands in what prefetch recalls; traps: a fact that must stay out is recalled; chat: anything is recalled."""
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, os.environ["HERMES_AGENT_REPO"])
data, part, verbose = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), sys.argv[2], "-v" in sys.argv
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
    os.environ["HERMES_HOME"] = home
    spec = importlib.util.spec_from_file_location("ko_probe", root / "__init__.py", submodule_search_locations=[str(root)])
    plugin = sys.modules["ko_probe"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    text = importlib.import_module("ko_probe.text")
    empty = text._KoTable({}, {}, frozenset(), frozenset(), frozenset())
    for label, table in (("without", empty), ("with", text._ko_table())):
        text._KO_TABLE[:] = [table]
        text.ko_verbs.cache_clear()
        text.analyze.cache_clear()
        provider = plugin.HolographicMemoryProvider(config={"db_path": f"{home}/{label}.db", "hrr_dim": 64})
        provider.initialize(session_id=label)
        ids = {provider._store.add_fact(f["text"]): f["id"] for f in data["facts"]}

        def recalled(query):
            block = provider.prefetch(query) or ""
            return [f["id"] for f in data["facts"] if f["text"] in block]

        first = five = own = others = 0
        for item in data[part]["form"]:
            found = [ids[f["fact_id"]] for f in provider._retriever.search(item["q"], min_trust=0.0, limit=5)]
            got = recalled(item["q"])
            first, five = first + (found[:1] == [item["fact"]]), five + (item["fact"] in found)
            own, others = own + (item["fact"] in got), others + len(set(got) - {item["fact"]})
            if verbose:
                print(label, item["q"], item["fact"], found, got)
        traps = sum(not set(i["not"]).isdisjoint(recalled(i["q"])) for i in data[part]["traps"])
        chat = [recalled(i["q"]) for i in data[part]["chat"]]
        n = len(data[part]["form"])
        print(f"{part}, {label} the dictionary: first {first}/{n}, in five {five}/{n}, recalled {own}/{n} (+ {others} others); "
              f"traps {traps}/{len(data[part]['traps'])}; small talk {sum(map(bool, chat))}/{len(chat)}")
        provider.shutdown()
