# Wiki pointer facts

A **wiki pointer line** is how the wiki ingest makes a page a topic of its own in the store. The line is written
through the ordinary `add_fact` path, and it names the page in a fixed shape:

```
[WIKI HINT - consult when relevant] Wiki page: <namespace>/[section/]<slug>.md | type: entity
```

Examples:

```
[WIKI HINT - consult when relevant] Wiki page: ai-agents/entities/llama-cpp.md | type: entity
[WIKI HINT] Wiki page: gaming/openmw/tamriel-rebuilt.md | type: location
```

## What the line links

The path is the only proper noun on such a line, so the entity extractor takes its parts:

- the **namespace** — the first segment (`ai-agents` → `ai agents`);
- the **page slug** — the last segment, minus `.md` (`llama-cpp.md` → `llama cpp`).

Dropped on purpose:

- a section directory in the middle (`gaming/openmw/tamriel-rebuilt.md` names `gaming` and `tamriel rebuilt`, not
  `openmw`);
- structural slugs — `index`, `schema`, `log`, `readme`, `overview`, `changelog`, `notes`, `todo`, `wiki index`,
  `wiki log`;
- a path with no namespace (`llama-cpp.md`): that is not a pointer to a wiki page;
- a name `delete_entity` removed: a path is text, and text never lifts a tombstone.

**The namespace is a hub, and that is deliberate.** A multi-word namespace (`ai agents`) becomes a known entity, so
from then on ordinary facts that say the phrase are linked to it as well — at add time, and in the second pass of
`rebuild_entity_index` ("Our team builds AI agents for clients" is linked to `ai agents`). A prefetch for a message
that mentions the phrase can therefore pull the wiki's pages into its entity stream. That is the cost of grouping
the pages of one wiki under one name; linking only the page slug would avoid it and lose the grouping. A one-word
name from a path (`memory`, `python`) does not spread this way: a one-word entity is matched in other facts only
when someone declared it, and names from a path are not declared. Two wikis with a page called `setup` still share
one `setup` entity.

## Limits

- Only the **first** pointer line of a fact is read (`re.search`).
- The `[WIKI HINT` marker is **case-sensitive**: `[wiki hint …]` is not a pointer.
- A page **renamed or moved** gets a new pointer text, so it is stored as a new fact and the old fact keeps its old
  links. A writer that keeps a page → fact id map can `change` or `end` the old fact on a rename.

## The cap (`prefetch_max_hints`)

A store with a lot of wiki ingest can fill most of a recall block with page stubs. `prefetch_max_hints` limits
how many pointer lines one block may hold. The default `0` disables the cap.

- The layouts and the extra streams (meaning and entity) apply the cap **while filling their slots**. If a pointer
  exceeds the cap, the next eligible fact can take its slot. With reranking and the cap enabled, clause-coverage
  matches get spare slots before keyword-only matches. When the cap is disabled, the two groups compete for spare
  slots in rerank order. Filling all slots requires enough eligible facts.
- A capped pointer remains eligible on later matching turns because the repeat window tracks only shown facts.
  The setting applies per block.
- The cap runs **before** `prefetch_max_tokens`, so a pointer that would be capped away never spends the budget's
  tokens (see [docs/context-budget.md](context-budget.md)).
- The cap counts a pointer by the same definition the linker uses (`entities.is_wiki_pointer`): the path checks
  above apply, code is blanked out, and only the first line is read. A fact that quotes the marker, or shows it as
  code, is a claim.

## What is not a pointer

The line is read only in this shape, so an ordinary note cannot turn words into pages:

- it must start a line, with the `[WIKI HINT …]` marker before `Wiki page:`;
- a value carrying a scheme (`https://…`) or starting with `//` (a protocol-relative URL) is refused: a URL is no
  page of this wiki;
- a leading byte-order mark is ignored: the marker still starts the fact;
- Markdown code is blanked out before the line is read — a fact that shows the format in backticks or a fenced block
  is documentation, not a pointer. The line breaks code covered are kept, so a pointer on the line right after a
  closing fence is read as usual.

```
Wiki page: https://en.wikipedia.org/wiki/Foo is a good intro     # no entities
[WIKI HINT] Wiki page: //example.com/wiki/foo.md                 # no entities (protocol-relative URL)
see Wiki page: gaming/openmw.md for the details                  # no entities (not a line of its own)
`[WIKI HINT] Wiki page: ai-agents/entities/llama-cpp.md`         # no entities (code)
```

## Who writes it

Anyone may: the line is a plain fact body, so bulk wiki ingest, a hand-written `add_fact`, or any other writer can
produce it. Nothing but the shape above is required — no tool call, no metadata, no declared names. Write the marker
and the path as one line at the start of the fact, and the namespace and page slug are linked when the fact is
stored.

## Existing stores

Linkage from a pointer line is part of the entity rules (`_ENTITY_RULES`, currently 5), so a store indexed by an
older release gets the links on its first writer open, without waiting for a re-ingest — up to 2,000 facts and
500,000 characters of text (`_AUTO_REBUILD_MAX_FACTS`, `_AUTO_REBUILD_MAX_CHARS`). In a larger store the facts
already there get them on `fact_store rebuild_entities`; new ones are linked as they are added. Re-adding the same text does
not restore links that another operation dropped: the relinking paths (`_link_entities`, `_detach_alias`,
`rebuild_entity_index`) all read a fact's text through one helper, `MemoryStore._implied_entity_ids`, so a pointer
fact keeps its namespace and page slug through an alias split as well.
