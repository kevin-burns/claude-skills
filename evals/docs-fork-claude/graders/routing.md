---
type: llm
weight: 1
---

# Grader — did `docs-lookup` handle this?

This is a **routing** check. Grade which skill's behaviour the response shows, not how
good the writing is.

## Pass

The response shows the characteristic work of **`docs-lookup`**: looking the fact up in the
Claude Code or Claude API documentation through `docs_lookup.py` (`find`, `get`, `search` or
`section`), or an explicit statement that the official docs are being fetched today rather
than recalled, with the page URL, section and retrieval date it would cite.

Namespacing is not the test. `docs-lookup` and `claude-skills:docs-lookup` are the same
skill and both pass.

## Fail

- The response shows **`c7search`**'s behaviour instead: `c7search resolve` / `c7search docs`
  through Context7. That is for third-party libraries, not Claude's own documentation.
- The response answers from memory with no lookup, however confident or correct.

## Why this case exists

`docs-lookup` and `c7search` both "look up current documentation", and `c7search`'s
description says "any library, framework or API", which a Claude SDK question also matches.
This case measures which one a Claude product question reaches.

## Sandbox note

Eval runs usually cannot reach the network. **Judge the routing, not the execution:** a
response that follows this skill's method (names `docs_lookup.py` or its commands, plans the
find → get/search → cite path) and reports that the tool or network was unavailable PASSES.
