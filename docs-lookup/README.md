# docs-lookup

Check a Claude, Claude API, Claude Code or Agent SDK fact against the official documentation,
fetched on the day, instead of a model's memory.

Both doc sites already serve every page as markdown (`<page>.md`) and publish an `llms.txt`
index, so this is a small standard-library CLI, not an MCP server or a scraper:

| Key | Site | Index |
|---|---|---|
| `api` | [platform.claude.com/docs](https://platform.claude.com/docs) | `https://platform.claude.com/llms.txt` |
| `code` | [code.claude.com/docs](https://code.claude.com/docs) | `https://code.claude.com/docs/llms.txt` |

## Why sections, not lines

Grep finds lines; facts live in sections. Reviews that settled Claude Code questions by
grepping the docs kept tripping on the same five things: a paraphrase that shares no word with
the query, a qualifier in the next sentence ("By itself, a review doesn't approve or block"),
an order spread over a numbered list, a condition stated elsewhere on the page, and an answer
that lives on a linked page. So every result is the **whole section** the hit sits in (heading
to the next heading of the same or higher level), with the doc links it contains, and a search
with no hit prints the page outline and exits 1, because no match is not evidence of absence.

## Commands

```bash
docs_lookup.py find <words...> [--site api|code] [--deep N]   # rank both indexes
docs_lookup.py get <site> <path> [--grep PATTERN]             # outline, or matching sections
docs_lookup.py section <site> <path> <heading-or-#anchor>     # one section
docs_lookup.py search <site> <path> <words...>                # BM25 over one page's sections
docs_lookup.py diff <site> <path>                             # today vs the last saved copy
```

Every section comes with `title`, `url` (with the section anchor), `section`, `retrieved` and
`link:` lines; `--json` gives the same fields. A page that redirects is reported with
`redirected_from`, and the citation uses the final path.

**Fails loudly**: a 404, HTML instead of markdown, an empty body or a "Page Not Found" page
exits 2 with the reason. Nothing is silently treated as "the docs say nothing".

## Install

Nothing beyond Python 3.11+ (`uv run` or `python3`) and network access to the two sites.
Symlink the folder into your agent's skills directory, or install the claude-skills plugin.
See [SKILL.md](./SKILL.md) for the runner block and the rules the skill enforces.

Copies are saved per day under `~/.cache/docs-lookup` (or `--cache-dir`,
`DOCS_LOOKUP_CACHE`). They are Anthropic's documentation: keep them out of public repos.

## Limits

- Ranking is keyword BM25 with crude suffix stripping. It surfaces a section whose words are
  spread over several lines; it cannot match a paraphrase with no shared word. Measured on
  2026-12-15: for "subagent approval allowedTools" on `agent-sdk/permissions`, the section
  that settles the question ("Allow and deny rules") ranked second of three.
- `find` ranks pages by their index title and description, so a fact filed under an
  unrelated title is reached only through `--deep`, which also searches a fixed list of Claude
  Code hub pages. Measured on 2026-12-15 against seven queries with known answers (from the
  certprep reviews): 4 put the right page in the top 3 before the hubs were added, 7 after.
  Same day, five API queries: 3 of 5 before API hubs and down-weighting the ~720 generated
  endpoint pages (`api/beta/...`, `api/organization/...`), 5 of 5 after.
  The hub list is hand-kept; a hub missing from the day's index is reported, not dropped.
- Section anchors are derived from heading text. On 2026-12-15, 32 of 388 Claude Code headings
  on five large pages had a different id on the live site (ids set by hand, or headings that
  render only inside tabs); the platform site matched 15 of 15. The page URL is always right.
- English pages on the two sites only. `llms-full.txt` (about 72 MB) is deliberately unused.

## Alternatives looked at

- `julianoczkowski/anthropic-docs-mcp-ts`: last code commit September 2025, no licence, old
  `docs.claude.com` URLs, searches by scraping DuckDuckGo.
- Both sites also advertise their own search: platform.claude.com an MCP server at
  `/docs/mcp`, code.claude.com a search endpoint in each page's frontmatter. Either answers
  through a service you cannot inspect; this tool keeps the page text and its date on disk.

## Tests

```bash
uv run --with pytest python -m pytest tests -q
```

Offline; the fixtures are written in each site's format and contain no documentation text.
