"""compact_tools: the short descriptions of the memory tools (issue #251). The tool list goes to the model with every
request; an owner with a small context, or a model without a prompt cache, turns this on and the pair costs at most
2,500 bytes of it. Nothing the tools can do is lost: `help` brings the full text, and every field still works."""
from __future__ import annotations

import json
import re

import pytest

from hermes_plugin_holographic import FACT_FEEDBACK_SCHEMA, FACT_STORE_SCHEMA, HolographicMemoryProvider
from test_bridge_f4 import STORE, STRANGER, SECRET, make_received, provider

GATE = 2500  # bytes the pair may add to the tool list: the gate of the report


@pytest.fixture
def opened(tmp_path):
    made = []

    def make(**config):
        p = HolographicMemoryProvider(config={"db_path": str(tmp_path / f"{len(made)}.db"), "hrr_dim": 64, **config})
        made.append(p)
        p.initialize(session_id="s1")
        return p
    yield make
    for p in made:
        p.shutdown()


def call(p, tool="fact_store", **args) -> dict:
    return json.loads(p.handle_tool_call(tool, args))


def texts(p) -> list[str]:
    return sorted(f["content"] for f in call(p, action="list")["facts"])


def on_the_wire(schemas) -> int:
    """What a tool list grows by: each schema as Hermes sends it, with the separator before it."""
    return sum(len(json.dumps({"type": "function", "function": s}, ensure_ascii=False).encode()) + 2 for s in schemas)


@pytest.mark.parametrize("config", [{}, {"compact_tools": "off"}, {"compact_tools": False}])
def test_off_the_tools_are_what_they_were(opened, config):
    p = opened(**config)
    assert p.get_tool_schemas() == [FACT_STORE_SCHEMA, FACT_FEEDBACK_SCHEMA]
    assert "Unknown action: help" in call(p, action="help")["error"]


@pytest.mark.parametrize("value", ["on", True])
def test_on_the_pair_fits_the_gate(opened, value):
    schemas = opened(compact_tools=value).get_tool_schemas()
    assert [s["name"] for s in schemas] == ["fact_store", "fact_feedback"]
    assert on_the_wire(schemas) <= GATE < on_the_wire([FACT_STORE_SCHEMA, FACT_FEEDBACK_SCHEMA])


def test_everyday_actions_need_no_help_first(opened):
    store, feedback = opened(compact_tools="on").get_tool_schemas()
    for action in ("search", "probe", "add", "change", "end", "correct", "forget", "help"):
        assert action in store["description"]
    assert feedback["parameters"]["properties"]["action"] == FACT_FEEDBACK_SCHEMA["parameters"]["properties"]["action"]


@pytest.mark.parametrize("action", ["add", "change"])
def test_each_write_of_a_text_asks_who_said_it(opened, action):
    """A new text stored without `origin` is nobody's ('unknown' in stats), even when the old one was the person's own
    word (`correct` keeps the old one's by itself). On a live model the short `change` that did not name the field lost it in 4 of 5 changes."""
    store = opened(compact_tools="on").get_tool_schemas()[0]["description"]
    fields = re.search(rf"\b{action} {{([^}}]*)}}", store).group(1)
    assert "origin" in [f.strip() for f in fields.split(",")]


def test_a_short_field_takes_what_the_full_one_takes(opened):
    """A field that drifts from the full schema would have the model send what the tool refuses."""
    for short, full in zip(opened(compact_tools="on").get_tool_schemas(), (FACT_STORE_SCHEMA, FACT_FEEDBACK_SCHEMA)):
        fields = full["parameters"]["properties"]
        assert short["parameters"]["required"] == full["parameters"]["required"]
        for name, field in short["parameters"]["properties"].items():
            if name == "more":  # the short schema's own
                continue
            assert field["type"] == fields[name]["type"] and field.get("items") == fields[name].get("items")
            if name != "action":  # the rest of the actions come with help
                assert field.get("enum") == fields[name].get("enum")


def test_help_brings_everything_the_short_text_leaves_out(opened):
    p = opened(compact_tools="on")
    call(p, action="add", content="Alice likes green tea")
    before = texts(p)
    answer = call(p, action="help")
    assert answer["help"] == FACT_STORE_SCHEMA["description"]
    assert answer["fields"] == FACT_STORE_SCHEMA["parameters"]["properties"]
    assert texts(p) == before


@pytest.mark.parametrize("extra", [lambda ids: {"more": {"from": ids}}, lambda ids: {"from": ids}])
def test_a_rare_action_works_with_its_fields_in_more_or_beside_it(opened, extra):
    p = opened(compact_tools="on")
    kept = call(p, action="add", content="Alice likes green tea")["fact_id"]
    copy = call(p, action="add", content="Alice enjoys green tea a lot")["fact_id"]
    assert call(p, action="merge", fact_id=kept, **extra([copy]))["merged"] == [copy]
    assert texts(p) == ["Alice likes green tea"]


def test_a_field_named_beside_more_wins(opened):
    p = opened(compact_tools="on")
    first = call(p, action="add", content="Alice likes green tea")["fact_id"]
    second = call(p, action="add", content="Bob owns a sailing boat")["fact_id"]
    call(p, action="forget", fact_id=second, more={"fact_id": first, "action": "end"})
    assert texts(p) == ["Alice likes green tea"]


@pytest.mark.parametrize("args", [
    {"action": "forget", "more": {"fact_id": 1.9}}, {"action": "forget", "more": {"fact_id": True}},
    {"action": "forget", "fact_id": 1, "more": "expect"}, {"action": "forget", "fact_id": 1, "more": [1]},
    {"action": "forget", "fact_id": 1, "more": {"expect": {"1": 999}}}])
def test_more_goes_through_the_checks_of_every_field(opened, args):
    p = opened(compact_tools="on")
    assert call(p, action="add", content="Alice likes green tea")["fact_id"] == 1
    assert "error" in call(p, **args)
    assert texts(p) == ["Alice likes green tea"]


def test_a_received_store_stays_its_owners(_isolated_hermes_home):
    make_received(_isolated_hermes_home, SECRET)
    ask = {"action": "search", "query": "amber ledger"}
    owner = provider(_isolated_hermes_home, compact_tools="on")
    stranger = provider(_isolated_hermes_home, chat_id=STRANGER, user_id=STRANGER, compact_tools="on")
    try:
        for schema in owner.get_tool_schemas()[:2]:
            assert schema["parameters"]["properties"]["store"]["enum"] == [STORE]
        assert "store" in call(owner, action="help")["fields"]
        for named in ({"store": STORE}, {"more": {"store": STORE}}):
            assert [f["content"] for f in call(owner, **ask, **named)["results"]] == [SECRET]
            refused = call(stranger, **ask, **named)
            assert "That store cannot be used here" in refused["error"] and "ledger" not in str(refused)
    finally:
        owner.shutdown()
        stranger.shutdown()


def test_the_setup_wizard_offers_it_and_keeps_the_choice():
    for config, shown in (({}, "false"), ({"compact_tools": True}, "true")):
        field = next(f for f in HolographicMemoryProvider(config=config).get_config_schema() if f["key"] == "compact_tools")
        assert field["default"] == shown and field["choices"] == ["true", "false"]
