---
name: docs-lookup
description: >-
  Check any Claude, Claude API, Claude Code or Agent SDK fact against the official docs fetched today (platform.claude.com and code.claude.com, read as markdown), instead of answering from memory, an older copy or an exam guide. Searches both llms.txt indexes, ranks a page's sections by keyword, and prints whole sections with title, url, section and retrieval date for citing. Use before stating any Claude product fact as true: in explanations, reviews, citations, question rationales and answers about models, API parameters, tools, permissions, settings, hooks, skills or subagents. Other libraries are c7search.
license: MIT
---

# docs-lookup

A stdlib-only CLI (`docs_lookup.py`) over the two Claude documentation sites. Both serve
every page as markdown at `<page>.md` and publish an `llms.txt` index, so there is nothing to
scrape and no MCP to install.

| Site key | Docs | Index |
|---|---|---|
| `api` (alias `platform`) | Claude API, models, Developer Platform | `https://platform.claude.com/llms.txt` |
| `code` (alias `cc`) | Claude Code, Agent SDK | `https://code.claude.com/docs/llms.txt` |

## The rules this skill exists to enforce

1. **The docs fetched today decide.** Not memory, not a cached copy from another day, not an
   exam guide, not a blog post. When any of those disagrees with the page, the page wins, and
   you say which one was wrong.
2. **Look it up before you state it.** Any Claude, Claude Code, Agent SDK or API fact that a
   decision, a citation, a review finding or an answer rides on.
3. **Quote the line, do not paraphrase it**, when a decision depends on it. Cite with the
   `url` (it carries the section anchor), the `section` and the `retrieved` date.
4. **No match is not evidence of absence.** Before you say "the docs don't say X", read the
   page outline and every candidate section in full, and follow the section's `link:` lines
   to the pages they point at. Grep misses paraphrase ("tools that don't ask before running"
   is never "approval"), qualifiers in the next sentence ("By itself, a review doesn't…"),
   order spread over a numbered list, conditions stated elsewhere on the page, and facts that
   live on a linked page.
5. **If the docs do not settle it, say so.** Name the pages and sections you read. Do not
   fill the gap.

## Running the helper

Call it by its **absolute path**; it sits next to this SKILL.md. If you know that directory,
set `DOCSLOOKUP_DIR` to it; otherwise the block below looks in the usual install directories.
Define the function at the start of each command block; shell state does not carry over.

```bash
UV="$(command -v uv || ls "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null | head -1)"
DOCSLOOKUP_DIR="${DOCSLOOKUP_DIR:-$(ls -d "$HOME/.claude/skills/docs-lookup" "$HOME/.agents/skills/docs-lookup" "$HOME/.copilot/skills/docs-lookup" 2>/dev/null | head -1)}"
docslook() { "$UV" run python "$DOCSLOOKUP_DIR/docs_lookup.py" "$@"; }
docslook find prompt caching ttl
```

Python 3.11 or later. Without uv, plain `python3` takes the same arguments. If `python3`
fails with `CERTIFICATE_VERIFY_FAILED`, that Python has no CA certificates: use uv, and do
not turn certificate checks off.

## The usual path

```bash
# 1. Which page? Ranks both indexes (titles and one-line descriptions).
docslook find subagent permissions allowedTools
docslook find zero data retention --site api

# 2. What is on it? The heading outline, with anchors.
docslook get code agent-sdk/permissions

# 3. Which sections answer it? Ranked by keyword (BM25), whole sections printed.
docslook search code agent-sdk/permissions subagent approval allowedTools

# 4. Or by pattern: every section containing a match, printed in full.
docslook get code agent-sdk/permissions --grep 'disallowed_?tools'

# 5. One section by heading text or anchor.
docslook section code agent-sdk/permissions "Allow and deny rules"
```

`find --deep N` fetches the top N pages **plus a fixed set of Claude Code hub pages**
(`memory`, `settings`, `permissions`, `mcp`, `headless`, `cli-reference`, `hooks`,
`sub-agents`, `skills` and a few more) and of the Claude API (`api/rate-limits`, `api/errors`,
prompt caching, refusals, stop reasons, compaction, batches, data retention, models) and
ranks all their sections in one step. Generated endpoint reference pages rank lower. Use it when
the fact may be filed under a page title you would not guess: `.claude/rules` is documented
in `memory`, not under "rules". It fetches up to four pages at a time and prints the pages it searched on stderr; a page
not in that list was not searched. `diff <site>
<path>` compares today's copy with the last saved one, to see what changed since a fact was
recorded. `--json` on every command gives `title`, `url`, `section`, `retrieved`, `links` and
`text` per section. `--refresh` refetches a page already fetched today.

To grep for a CLI flag, attach the pattern with `=` so it is not read as an option:
`docslook get code cli-reference --grep=--max-turns`.

A path may be given as `agent-sdk/permissions`, `/docs/en/agent-sdk/permissions.md` or the
full URL. With a full URL the site argument can be left out:
`docslook get https://code.claude.com/docs/en/memory.md --grep paths`.

## Reading the output

Each section prints a header, then the section from its heading to the next heading of the
same or higher level, so its subsections, tables, numbered lists and the sentence after a
match come with it:

```
== Allow and deny rules
title: Configure permissions
url: https://code.claude.com/docs/en/agent-sdk/permissions#allow-and-deny-rules
section: Allow and deny rules
retrieved: 2026-12-15
matched: <each line the --grep hit, verbatim>
link: https://code.claude.com/docs/en/agent-sdk/permissions#how-permissions-are-evaluated
link: ...
---
## Allow and deny rules
...
```

- `section:` names the ancestors too (`Tool-specific permission rules > Bash`).
- `link:` lines are doc pages the section points to. When the answer continues there, fetch
  it: `docslook get code permissions --grep …` or `section` with the anchor.
- **Read the heading critically.** A section's heading is where the page put the text, not
  a label for every fact in it: the API rate-limits page states how OTPM treats `max_tokens`
  under "Cache-aware ITPM". Cite the heading the tool reports, and quote the sentence, so the
  reader is not misled by the heading alone.
- **Anchors are derived from the heading text**, following each site's rules as measured. On
  2026-12-15, 32 of 388 Claude Code headings on five large pages had a different id on the site:
  ids set by hand ("Wrappers" is `#process-wrappers`) or headings inside tabs and accordions.
  The platform site matched 15 of 15. The page URL is always right; cite the `section` name with
  it so a reader can find the place if the anchor does not jump. `section` accepts the site's
  own anchors from `link:` lines too, with punctuation ignored.
- `redirected_from:` means the path you asked for has moved. **Cite the `url`, not the old
  path.**

## Exit codes and failures

| Code | Meaning |
|---|---|
| 0 | found |
| 1 | `find`, `--grep` or `search` matched nothing; `get` and `search` print the page outline. Under `--json`, stdout is `[]` and the message goes to stderr. **Read the outline (rule 4); this is not an answer.** |
| 2 | error: 404, HTML instead of markdown, an empty or frontmatter-only body, a "not found" page, a redirect off the English docs, an undecodable body, a network or cache failure, an ambiguous heading, a bad argument. The message says which. |
| 141 | the reader closed the pipe early (`\| head`): the output you saw is partial. |

A 404 is never "the docs say nothing": the page moved or the path is wrong. Run `find`.

## Cache

Every fetch is saved as `<cache>/<site>/<path>/<YYYY-MM-DD>.md` (the local calendar date,
fixed once per run); indexes as
`<cache>/<site>/_index/<date>.txt`. Same-day calls reuse the copy; a new day refetches. The
cache is `--cache-dir`, else `$DOCS_LOOKUP_CACHE`, else `~/.cache/docs-lookup`. A project
that wants its copies beside its own sources points it there (for example
`--cache-dir sources/docs-cache`). Saved copies are Anthropic's documentation: keep them out
of public repos.

## What it does not do

- **It does not read `llms-full.txt`** (about 72 MB). The index plus page fetches is enough.
- **It does not understand meaning.** Ranking is keyword BM25 with crude suffix stripping
  (approve, approval, approved meet); a paraphrase with no shared word still needs you to read
  the candidate sections. That is what rule 4 is for.
- **It covers the English docs on the two sites above only.** Release notes, the Anthropic
  blog, the status page, GitHub issues and other languages are not searched.
- **It does not answer.** It prints what the page says; deciding what that means is yours.
