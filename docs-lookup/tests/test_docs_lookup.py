"""Offline tests for docs_lookup.py. Fixtures are written in each site's shape; no doc text
is copied from either site."""
import email.message
import importlib.util
import io
import json
import pathlib
import sys
from contextlib import redirect_stdout

import pytest

CLI = pathlib.Path(__file__).resolve().parents[1] / "docs_lookup.py"
_spec = importlib.util.spec_from_file_location("docs_lookup", CLI)
dl = importlib.util.module_from_spec(_spec)
sys.modules["docs_lookup"] = dl  # dataclasses look the module up by name
_spec.loader.exec_module(dl)

API, CODE = dl.SITES["api"], dl.SITES["code"]

CODE_INDEX = """# Widget Docs

## Getting started

- [Overview](https://code.claude.com/docs/en/overview.md): What the widget tool is and where it runs.
- [Configure access](https://code.claude.com/docs/en/agent-sdk/access.md): Control agent tools: allow and deny rules.
- [Changelog](https://code.claude.com/docs/en/changelog.md): Release notes.
"""

API_INDEX = """# Platform docs

- English (en) - 10 pages - /docs - Content included below
- [Full text](https://platform.claude.com/llms-full.txt)

### Data

- [Data retention](https://platform.claude.com/docs/en/manage/data-retention.md) - Retention and ZDR
- [Features overview](https://platform.claude.com/docs/en/build/overview.md)
"""

CODE_PAGE = """---
agent:
  endpoint: https://example.invalid/search
---

> ## Documentation Index
> Fetch the index at: https://code.claude.com/docs/llms.txt

# Configure access

> Control what the agent may do.

## Allow and deny rules

When you set `allowedTools`, entries join the allow list in the [evaluation flow](#how-rules-are-evaluated).
Helpers such as `Spawn` don't ask before running. By itself, a review doesn't approve or block.

```bash
# this is a comment, not a heading
run --thing
```

### Subagent rules

A subagent inherits the parent's approval mode. See [modes](https://code.claude.com/docs/en/modes.md#critical-paths).

## How rules are evaluated

1. Deny rules are checked first.
2. Then ask rules.
3. Then allow rules.

See the [settings page](/docs/en/settings.md) and [external](https://example.com/x).
"""

API_PAGE = """---
title: Data retention
url: https://platform.claude.com/docs/en/manage/data-retention
description: How data is kept.
---

Intro paragraph with a [link](https://platform.claude.com/docs/en/build/overview).

## Legacy ZDR

Legacy text.

## Scope of ZDR

Scope text.
"""


class FakeFetch:
    def __init__(self, routes):
        self.routes = routes  # url -> Fetched
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        if url not in self.routes:
            return dl.Fetched(url, url, 404, "text/plain", "Not found")
        return self.routes[url]


def ok(url, body, final=None, ctype="text/markdown; charset=utf-8"):
    return dl.Fetched(url, final or url, 200, ctype, body)


@pytest.fixture
def docs(tmp_path):
    def make(routes):
        return dl.Docs(dl.Cache(tmp_path), fetch=FakeFetch(routes))
    return make


def code_page():
    return dl.parse_page(CODE, "agent-sdk/access", CODE_PAGE, "2026-12-15")


# --- paths and sites -------------------------------------------------------

@pytest.mark.parametrize("raw", ["agent-sdk/access", "/docs/en/agent-sdk/access.md",
                                 "en/agent-sdk/access", "agent-sdk/access#allow",
                                 "https://code.claude.com/docs/en/agent-sdk/access.md"])
def test_normalise_path_forms(raw):
    site, path = dl.normalise_path(CODE, raw)
    assert (site.key, path) == ("code", "agent-sdk/access")


def test_full_url_picks_its_own_site():
    site, path = dl.normalise_path(CODE, "https://platform.claude.com/docs/en/manage/x")
    assert (site.key, path) == ("api", "manage/x")


@pytest.mark.parametrize("raw", ["../etc/passwd", "", "a b", "https://evil.example/docs/en/x"])
def test_bad_paths_refused(raw):
    with pytest.raises(dl.LookupError_):
        dl.normalise_path(CODE, raw)


def test_site_aliases():
    assert dl.resolve_site("platform").key == "api"
    assert dl.resolve_site("cc").key == "code"
    with pytest.raises(dl.LookupError_):
        dl.resolve_site("bedrock")


# --- index -----------------------------------------------------------------

def test_index_parses_both_description_styles():
    code = dl.parse_index(CODE, CODE_INDEX)
    assert [e.path for e in code] == ["overview", "agent-sdk/access", "changelog"]
    assert code[1].description.startswith("Control agent tools")
    api = dl.parse_index(API, API_INDEX)
    assert [e.path for e in api] == ["manage/data-retention", "build/overview"]  # llms-full skipped
    assert api[0].description == "Retention and ZDR" and api[0].group == "Data"
    assert api[1].description == ""


def test_empty_index_is_an_error(docs):
    d = docs({API.index_url: ok(API.index_url, "# nothing here\n")})
    with pytest.raises(dl.LookupError_, match="zero entries"):
        d.index(API)


def test_index_cached_for_the_day(docs):
    d = docs({CODE.index_url: ok(CODE.index_url, CODE_INDEX)})
    d.index(CODE)
    d.index(CODE)
    assert d.fetch.calls == [CODE.index_url]


# --- fail loudly -----------------------------------------------------------

@pytest.mark.parametrize("fetched,match", [
    (dl.Fetched("u", "u", 404, "text/plain", "Not found"), "404"),
    (dl.Fetched("u", "u", 500, "text/plain", "oops"), "HTTP 500"),
    (dl.Fetched("u", "u", 200, "text/html", "<p>hi</p>"), "HTML"),
    (dl.Fetched("u", "u", 200, "text/markdown", "<!DOCTYPE html><html>"), "HTML"),
    (dl.Fetched("u", "u", 200, "text/markdown", "  \n "), "empty"),
    (dl.Fetched("u", "u", 200, "text/markdown", "> idx\n\n# Page Not Found\n\nGone."), "not found"),
])
def test_check_markdown_fails_loudly(fetched, match):
    with pytest.raises(dl.LookupError_, match=match):
        dl.check_markdown(fetched)


def test_cli_exit_code_on_404(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dl, "http_get", FakeFetch({}))
    rc = dl.main(["get", "code", "nope", "--cache-dir", str(tmp_path)])
    assert rc == 2
    assert "404" in capsys.readouterr().err


# --- parsing and sections --------------------------------------------------

def test_headings_skip_code_fences_and_frontmatter():
    page = code_page()
    assert [(h.level, h.text) for h in page.headings] == [
        (1, "Configure access"), (2, "Allow and deny rules"), (3, "Subagent rules"),
        (2, "How rules are evaluated")]
    assert page.title == "Configure access"


def test_title_from_frontmatter():
    page = dl.parse_page(API, "manage/data-retention", API_PAGE, "2026-12-15")
    assert page.title == "Data retention"
    assert dl.sections(page)[0].heading is None  # intro before the first heading


def test_slugify_matches_site_anchors():
    assert dl.slugify("Exec wrappers and `find` actions") == "exec-wrappers-and-find-actions"
    assert dl.slugify("Legacy zero data retention (Legacy ZDR)") == \
        "legacy-zero-data-retention-legacy-zdr"


def test_section_runs_to_next_heading_of_same_or_higher_level():
    sec = dl.find_section(code_page(), "Allow and deny rules")
    text = sec.text()
    assert "### Subagent rules" in text            # child included
    assert "How rules are evaluated" not in text   # sibling excluded
    assert sec.url == "https://code.claude.com/docs/en/agent-sdk/access#allow-and-deny-rules"


def test_find_section_by_anchor_and_ambiguity():
    page = code_page()
    assert dl.find_section(page, "#how-rules-are-evaluated").heading.text == "How rules are evaluated"
    with pytest.raises(dl.LookupError_, match="headings match"):
        dl.find_section(page, "rules")
    with pytest.raises(dl.LookupError_, match="Outline"):
        dl.find_section(page, "nothing like this")


def test_trail_names_ancestors():
    sec = dl.find_section(code_page(), "Subagent rules")
    assert sec.trail() == "Allow and deny rules > Subagent rules"


# --- grep returns whole sections ------------------------------------------

def test_grep_returns_the_whole_section_with_its_qualifier():
    found = dl.grep_sections(code_page(), "approve")
    assert len(found) == 1
    sec, matched = found[0]
    assert sec.heading.text == "Allow and deny rules"
    assert "By itself" in matched[0]          # the qualifier travels with the hit
    assert "allowedTools" in sec.text()       # and so does the rest of the section


def test_grep_keeps_a_numbered_list_together():
    sec, _ = dl.grep_sections(code_page(), "Deny rules are checked")[0]
    assert "1. Deny" in sec.text() and "3. Then allow" in sec.text()


def test_grep_hit_in_child_is_folded_into_printed_parent():
    found = dl.grep_sections(code_page(), "allowedTools|approval mode")
    assert [s.heading.text for s, _ in found] == ["Allow and deny rules"]
    assert len(found[0][1]) == 2


def test_grep_no_hit_exits_1_and_prints_outline(docs, tmp_path, monkeypatch):
    url = dl.page_url(CODE, "agent-sdk/access", md=True)
    monkeypatch.setattr(dl, "http_get", FakeFetch({url: ok(url, CODE_PAGE)}))
    out = io.StringIO()
    with redirect_stdout(out):
        rc = dl.main(["get", "code", "agent-sdk/access", "--grep", "zzz", "--cache-dir",
                      str(tmp_path)])
    assert rc == 1
    assert "NOT evidence" in out.getvalue() and "How rules are evaluated" in out.getvalue()


# --- ranking ---------------------------------------------------------------

def test_stem_joins_word_forms():
    assert dl.stem("approval") == dl.stem("approve") == dl.stem("approved") == dl.stem("approving")


def test_tokens_split_identifiers():
    toks = dl.tokens("allowedTools disallowed_tools")
    assert dl.stem("allowedtools") in toks and dl.stem("allowed") in toks
    assert dl.stem("tools") in toks and dl.stem("disallowed") in toks


def test_bm25_finds_section_where_no_line_has_every_word():
    page = code_page()
    query = "subagent approval allowedTools"
    assert not any(all(w.lower() in line.lower() for w in query.split()) for line in page.lines)
    top = dl.rank_sections(query, dl.sections(page), 1)
    assert top[0][1].heading.text in ("Allow and deny rules", "Subagent rules")


def test_bm25_zero_scores_dropped():
    assert dl.rank_sections("kubernetes", dl.sections(code_page()), 5) == []


# --- links -----------------------------------------------------------------

def test_doc_links_resolved_and_filtered():
    page = code_page()
    links = dl.doc_links(dl.find_section(page, "How rules are evaluated"))
    assert links == ["https://code.claude.com/docs/en/settings"]  # external dropped, .md dropped
    allow = dl.doc_links(dl.find_section(page, "Allow and deny rules"))
    assert "https://code.claude.com/docs/en/agent-sdk/access#how-rules-are-evaluated" in allow
    assert "https://code.claude.com/docs/en/modes#critical-paths" in allow


# --- fetching, redirects, cache, diff --------------------------------------

def test_redirect_reported_and_cached_under_final_path(docs):
    old = dl.page_url(API, "build/zdr", md=True)
    new = dl.page_url(API, "manage/data-retention", md=True)
    d = docs({old: ok(old, API_PAGE, final=new)})
    page = d.page(API, "build/zdr")
    assert page.path == "manage/data-retention"
    assert page.redirected_from == "https://platform.claude.com/docs/en/build/zdr"
    record = dl.citation(dl.sections(page)[1])
    assert record["url"].startswith("https://platform.claude.com/docs/en/manage/data-retention#")
    assert record["redirected_from"].endswith("/build/zdr")
    again = d.page(API, "build/zdr")              # same day: served from cache via the map
    assert again.redirected_from == page.redirected_from and d.fetch.calls == [old]


def test_page_cached_for_the_day_and_refresh_refetches(tmp_path):
    url = dl.page_url(CODE, "agent-sdk/access", md=True)
    fetch = FakeFetch({url: ok(url, CODE_PAGE)})
    dl.Docs(dl.Cache(tmp_path), fetch=fetch).page(CODE, "agent-sdk/access")
    dl.Docs(dl.Cache(tmp_path), fetch=fetch).page(CODE, "agent-sdk/access")
    assert len(fetch.calls) == 1
    dl.Docs(dl.Cache(tmp_path), refresh=True, fetch=fetch).page(CODE, "agent-sdk/access")
    assert len(fetch.calls) == 2


def test_citation_fields():
    record = dl.citation(dl.find_section(code_page(), "Subagent rules"), matched=["x"])
    assert set(record) >= {"title", "url", "section", "retrieved", "links", "text", "matched"}
    assert record["retrieved"] == "2026-12-15"


def test_diff_against_last_saved_copy(tmp_path, monkeypatch, capsys):
    cache = dl.Cache(tmp_path)
    cache.write(cache.page_file(CODE, "agent-sdk/access", "2026-12-01"),
                CODE_PAGE.replace("checked first", "checked last"))
    url = dl.page_url(CODE, "agent-sdk/access", md=True)
    monkeypatch.setattr(dl, "http_get", FakeFetch({url: ok(url, CODE_PAGE)}))
    rc = dl.main(["diff", "code", "agent-sdk/access", "--cache-dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0 and "-1. Deny rules are checked last." in out and \
        "+1. Deny rules are checked first." in out


def test_find_json_lists_both_sites(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dl, "http_get", FakeFetch({
        CODE.index_url: ok(CODE.index_url, CODE_INDEX),
        API.index_url: ok(API.index_url, API_INDEX)}))
    rc = dl.main(["find", "retention", "rules", "--json", "--cache-dir", str(tmp_path)])
    rows = json.loads(capsys.readouterr().out)
    assert rc == 0 and {r["site"] for r in rows} == {"api", "code"}
    assert all(set(r) >= {"title", "url", "retrieved"} for r in rows)


def test_no_hit_under_json_keeps_stdout_parseable(tmp_path, monkeypatch, capsys):
    url = dl.page_url(CODE, "agent-sdk/access", md=True)
    monkeypatch.setattr(dl, "http_get", FakeFetch({url: ok(url, CODE_PAGE)}))
    rc = dl.main(["get", "code", "agent-sdk/access", "--grep", "zzz", "--json",
                  "--cache-dir", str(tmp_path)])
    out, err = capsys.readouterr()
    assert rc == 1 and json.loads(out) == [] and "NOT evidence" in err


class FakeResponse:
    def __init__(self, status, body="", headers=None, raw=None):
        self.status, self._headers = status, headers or {}
        self._body = raw if raw is not None else body.encode()
        self.msg = email.message.Message()
        for key, value in self._headers.items():
            self.msg[key] = value

    def read(self):
        return self._body

    def getheader(self, name, default=None):
        return self._headers.get(name, default)


class FakeConnection:
    script = []   # (host, path) -> response, consumed in order
    seen = []

    def __init__(self, host):
        self.host = host

    def request(self, method, path, headers):
        FakeConnection.seen.append((self.host, path))

    def getresponse(self):
        return FakeConnection.script.pop(0)

    def close(self):
        pass


def test_http_get_follows_redirect_on_doc_host(monkeypatch):
    FakeConnection.seen = []
    FakeConnection.script = [
        FakeResponse(308, headers={"Location": "/docs/en/manage/data-retention.md"}),
        FakeResponse(200, "# Data retention\n", {"Content-Type": "text/markdown"})]
    monkeypatch.setattr(dl, "_connection", FakeConnection)
    got = dl.http_get("https://platform.claude.com/docs/en/build/zdr.md")
    assert got.status == 200
    assert got.final_url == "https://platform.claude.com/docs/en/manage/data-retention.md"
    assert FakeConnection.seen[1] == ("platform.claude.com", "/docs/en/manage/data-retention.md")


@pytest.mark.parametrize("location", ["https://evil.example/x.md", "http://platform.claude.com/x"])
def test_http_get_refuses_redirect_off_the_doc_hosts(monkeypatch, location):
    FakeConnection.script = [FakeResponse(302, headers={"Location": location})]
    monkeypatch.setattr(dl, "_connection", FakeConnection)
    with pytest.raises(dl.LookupError_, match="refusing"):
        dl.http_get("https://code.claude.com/docs/en/x.md")


def test_http_get_stops_redirect_loops(monkeypatch):
    FakeConnection.script = [FakeResponse(302, headers={"Location": "/docs/en/a.md"})] * 10
    monkeypatch.setattr(dl, "_connection", FakeConnection)
    with pytest.raises(dl.LookupError_, match="redirects"):
        dl.http_get("https://code.claude.com/docs/en/a.md")


# --- find --deep reaches hub pages; a URL names its own site ----------------

def test_deep_includes_hubs_and_warns_on_missing(tmp_path, monkeypatch, capsys):
    index = CODE_INDEX + "- [Memory](https://code.claude.com/docs/en/memory.md): How memory works.\n"
    memory = "# Memory\n\n## Path-specific rules\n\nRules in .claude/rules take a `paths` key.\n"
    routes = {CODE.index_url: ok(CODE.index_url, index)}
    for path, body in (("overview", "# Overview\n\nWidget.\n"), ("memory", memory)):
        url = dl.page_url(CODE, path, md=True)
        routes[url] = ok(url, body)
    monkeypatch.setattr(dl, "HUBS", {"code": ("memory", "gone-page"), "api": ()})
    monkeypatch.setattr(dl, "http_get", FakeFetch(routes))
    rc = dl.main(["find", "widget", "--site", "code", "--deep", "1", "--json",
                  "--cache-dir", str(tmp_path)])
    out, err = capsys.readouterr()
    assert rc == 0
    assert "code/memory" in err and "searched 2 pages" in err
    assert "gone-page is not in today's index" in err
    rc = dl.main(["find", "widget", "paths", "rules", "--site", "code", "--deep", "1", "--json",
                  "--cache-dir", str(tmp_path)])
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["url"] == "https://code.claude.com/docs/en/memory#path-specific-rules"


def test_hub_list_entries_are_valid_paths():
    for key, hubs in dl.HUBS.items():
        for hub in hubs:
            assert dl.normalise_path(dl.SITES[key], hub) == (dl.SITES[key], hub)


def test_url_without_site_argument(tmp_path, monkeypatch, capsys):
    url = dl.page_url(CODE, "agent-sdk/access", md=True)
    monkeypatch.setattr(dl, "http_get", FakeFetch({url: ok(url, CODE_PAGE)}))
    rc = dl.main(["get", "https://code.claude.com/docs/en/agent-sdk/access.md", "--grep",
                  "checked first", "--cache-dir", str(tmp_path)])
    assert rc == 0 and "How rules are evaluated" in capsys.readouterr().out
    assert dl.infer_site(["section", "https://platform.claude.com/docs/en/x", "h"]) == \
        ["section", "api", "https://platform.claude.com/docs/en/x", "h"]
    assert dl.infer_site(["get", "code", "memory"]) == ["get", "code", "memory"]


def test_generated_api_reference_is_down_weighted(tmp_path, monkeypatch, capsys):
    index = ("### API reference\n\n- [Rate limits](https://platform.claude.com/docs/en/api/rate-limits.md)"
             "\n\n### API Reference\n\n- [Update rate limits](https://platform.claude.com/docs/en/"
             "api/organization/rate_limits/update.md) - rate limits rate limits\n")
    entries = dl.parse_index(API, index)
    assert [e.weight for e in entries] == [1.0, dl.REFERENCE_WEIGHT]
    monkeypatch.setattr(dl, "http_get", FakeFetch({API.index_url: ok(API.index_url, index)}))
    dl.main(["find", "rate", "limits", "--site", "api", "--json", "--cache-dir", str(tmp_path)])
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["path"] == "api/rate-limits"



# --- review fixes, 2026-12-15 ------------------------------------------------

def test_redirect_to_the_other_doc_host_is_detected(docs):
    old = dl.page_url(API, "agent-sdk/overview", md=True)
    new = dl.page_url(CODE, "agent-sdk/overview", md=True)
    d = docs({old: ok(old, "# Agent SDK\n\n## Install\n\nText.\n", final=new)})
    page = d.page(API, "agent-sdk/overview")
    assert page.site.key == "code" and page.url == "https://code.claude.com/docs/en/agent-sdk/overview"
    assert page.redirected_from == "https://platform.claude.com/docs/en/agent-sdk/overview"
    again = d.page(API, "agent-sdk/overview")  # same day: the map sends it to the other host
    assert again.site.key == "code" and d.fetch.calls == [old]


def test_corrupt_redirect_map_is_ignored_not_fatal(docs, capsys):
    url = dl.page_url(CODE, "agent-sdk/access", md=True)
    d = docs({url: ok(url, CODE_PAGE)})
    f = d.cache.root / "code" / "_redirects.json"
    f.parent.mkdir(parents=True)
    f.write_text('{"half": ')
    assert d.page(CODE, "agent-sdk/access").title == "Configure access"
    assert "ignoring unreadable redirect map" in capsys.readouterr().err


def test_cache_write_is_atomic_and_keeps_crlf(tmp_path):
    target = tmp_path / "x" / "2026-12-15.md"
    dl.Cache.write(target, "# T\r\n\r\nbody\r\n")
    assert target.read_bytes() == b"# T\r\n\r\nbody\r\n"
    assert [p.name for p in target.parent.iterdir()] == ["2026-12-15.md"]  # no temp left


def test_unexpected_errors_exit_2_not_1(tmp_path, monkeypatch, capsys):
    url = dl.page_url(CODE, "agent-sdk/access", md=True)
    monkeypatch.setattr(dl, "http_get", FakeFetch({url: ok(url, CODE_PAGE)}))
    blocked = tmp_path / "ro"
    blocked.write_text("a file where the cache directory should be")
    rc = dl.main(["get", "code", "agent-sdk/access", "--cache-dir", str(blocked)])
    assert rc == 2 and "error:" in capsys.readouterr().err


def test_strict_decode_and_charset(monkeypatch):
    FakeConnection.script = [FakeResponse(200, headers={"Content-Type": "text/markdown; charset=utf-8"},
                                          raw=b"caf\xe9")]
    monkeypatch.setattr(dl, "_connection", FakeConnection)
    with pytest.raises(dl.LookupError_, match="did not decode"):
        dl.http_get("https://code.claude.com/docs/en/x.md")
    FakeConnection.script = [FakeResponse(200, headers={"Content-Type": "text/markdown; charset=latin-1"},
                                          raw=b"caf\xe9")]
    assert dl.http_get("https://code.claude.com/docs/en/x.md").body == "café"
    FakeConnection.script = [FakeResponse(200, headers={"Content-Encoding": "gzip"}, raw=b"\x1f\x8b")]
    with pytest.raises(dl.LookupError_, match="Content-Encoding"):
        dl.http_get("https://code.claude.com/docs/en/x.md")


@pytest.mark.parametrize("style,heading,anchor", [
    ("code", "Troubleshoot a setting that doesn't apply", "troubleshoot-a-setting-that-doesn’t-apply"),
    ("code", "Broken settings in a `-p` run", "broken-settings-in-a-p-run"),
    ("code", "The `/hooks` menu", "the-/hooks-menu"),
    ("code", "Exec wrappers and `find` actions", "exec-wrappers-and-find-actions"),
    ("platform", "Replacing the `max_tokens=1` workaround", "replacing-the-max-tokens-1-workaround"),
    ("platform", "Legacy zero data retention (Legacy ZDR)", "legacy-zero-data-retention-legacy-zdr"),
])
def test_slugify_matches_live_ids(style, heading, anchor):
    assert dl.slugify(heading, style) == anchor


def test_cited_url_percent_encodes_the_anchor_and_section_accepts_either_form():
    page = dl.parse_page(CODE, "hooks", "# Hooks\n\n## The `/hooks` menu\n\nText.\n", "2026-12-15")
    sec = dl.find_section(page, "#the-%2Fhooks-menu")
    assert sec.url == "https://code.claude.com/docs/en/hooks#the-%2Fhooks-menu"
    assert dl.find_section(page, "the-hooks-menu").heading.text == "The `/hooks` menu"


def test_h1_is_not_a_section_that_swallows_the_page():
    page = dl.parse_page(CODE, "p", "# Title\n\nIntro about lifecycle.\n\n## Later\n\nlifecycle again.\n",
                         "2026-12-15")
    found = dl.grep_sections(page, "lifecycle")
    assert [s.name for s, _ in found] == ["Title", "Later"]
    assert "Later" not in found[0][0].text()


def test_nested_fences_and_closing_hashes():
    text = ("# Skills\n\n````markdown\n```bash\n# install deps\n```\n````\n\n## Real section\n\n"
            "## C#\n\n## Done ##\n")
    page = dl.parse_page(CODE, "skills", text, "2026-12-15")
    assert [h.text for h in page.headings] == ["Skills", "Real section", "C#", "Done"]


def test_find_no_match_under_json_and_bad_counts(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dl, "http_get", FakeFetch({CODE.index_url: ok(CODE.index_url, CODE_INDEX)}))
    rc = dl.main(["find", "zzqq", "--site", "code", "--json", "--cache-dir", str(tmp_path)])
    out, err = capsys.readouterr()
    assert rc == 1 and json.loads(out) == [] and "no index entry" in err
    with pytest.raises(SystemExit) as exc:
        dl.main(["find", "x", "--limit", "0"])
    assert exc.value.code == 2


def test_index_path_traversal_and_image_links_rejected():
    entries = dl.parse_index(CODE, "- [X](https://code.claude.com/docs/en/../../escape.md): x\n")
    assert entries == []
    page = dl.parse_page(API, "p", "## A\n\n![d](/docs/images/a.svg) [g](/docs/en/guide)\n", "2026-12-15")
    assert dl.doc_links(dl.sections(page)[0]) == ["https://platform.claude.com/docs/en/guide"]


def test_infer_site_looks_only_after_the_subcommand():
    argv = ["find", "diff", "https://code.claude.com/docs/en/x"]
    assert dl.infer_site(argv) == argv
    with pytest.raises(dl.LookupError_, match="not one of the doc sites"):
        dl.infer_site(["get", "https://evil.example/docs/en/x.md"])


def test_stem_plurals_in_ies():
    assert dl.stem("policies") == dl.stem("policy") and dl.stem("denies") == dl.stem("deny")



# --- red-team fixes, 2026-12-15 ----------------------------------------------

@pytest.mark.parametrize("body", [
    "# Page not found\n\nGone.", "# 404\n\nThis page could not be found.",
    "## This page could not be found\n", "---\ntitle: x\n---\n\n   \n",
    "﻿<!DOCTYPE html><html></html>",
])
def test_soft_errors_refused(body):
    with pytest.raises(dl.LookupError_):
        dl.check_markdown(dl.Fetched("u", "u", 200, "text/plain", body))


def test_a_page_that_discusses_404s_is_not_refused():
    body = "# Errors\n\n## 404 errors\n\nA 404 means not found.\n"
    assert dl.check_markdown(dl.Fetched("u", "u", 200, "text/markdown", body)) == body


def test_case_variant_path_is_not_served_from_a_case_insensitive_cache(tmp_path):
    url_ok = dl.page_url(API, "api/rate-limits", md=True)
    fetch = FakeFetch({url_ok: ok(url_ok, API_PAGE)})
    d = dl.Docs(dl.Cache(tmp_path), fetch=fetch)
    d.page(API, "api/rate-limits")
    with pytest.raises(dl.LookupError_, match="404"):
        d.page(API, "API/Rate-Limits")  # must ask the site, which 404s, not reuse the copy


def test_redirect_off_the_english_docs_is_an_error(docs):
    old = dl.page_url(API, "old-guide", md=True)
    d = docs({old: ok(old, "# Ja\n\nText.\n", final="https://platform.claude.com/docs/ja/old-guide.md")})
    with pytest.raises(dl.LookupError_, match="not a doc page path"):
        d.page(API, "old-guide")


def test_index_drift_is_warned(capsys):
    entries = dl.parse_index(CODE, CODE_INDEX + "- [Rules](/docs/en/rules.md): relative now\n")
    assert len(entries) == 3 and "look like entries" in capsys.readouterr().err


def test_card_href_links_are_listed():
    page = dl.parse_page(API, "p", '## Next steps\n\n<Card title="Go" href="/docs/en/guide" />\n',
                         "2026-12-15")
    assert dl.doc_links(dl.sections(page)[0]) == ["https://platform.claude.com/docs/en/guide"]


def test_find_deep_with_no_matching_section_exits_1(tmp_path, monkeypatch, capsys):
    url = dl.page_url(CODE, "overview", md=True)
    monkeypatch.setattr(dl, "HUBS", {"code": (), "api": ()})
    monkeypatch.setattr(dl, "http_get", FakeFetch({CODE.index_url: ok(CODE.index_url, CODE_INDEX),
                                                    url: ok(url, "# Overview\n\nNothing relevant.\n")}))
    rc = dl.main(["find", "widget", "--site", "code", "--deep", "1", "--json", "--cache-dir",
                  str(tmp_path), "--refresh"])
    out, err = capsys.readouterr()
    # "widget" is in the index entry but not on the page
    assert rc == 1 and json.loads(out) == [] and "NOT evidence" in err


def test_slug_dot_rule():
    assert dl.slugify("CLAUDE.md files", "code") == "claude-md-files"



def test_deep_fetches_in_parallel_keeps_order_and_reports_failures(tmp_path, monkeypatch, capsys):
    import threading
    import time
    paths = ["memory", "mcp", "hooks", "skills", "settings"]
    index = "".join(f"- [{p}](https://code.claude.com/docs/en/{p}.md): widget {p}\n" for p in paths)
    live, peak, lock = [0], [0], threading.Lock()

    class SlowFetch(FakeFetch):
        def __call__(self, url):
            with lock:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
            time.sleep(0.05)
            with lock:
                live[0] -= 1
            return super().__call__(url)

    routes = {CODE.index_url: ok(CODE.index_url, index)}
    for p in paths[:-1]:  # "settings" is missing: a 404 that must be reported, not hidden
        u = dl.page_url(CODE, p, md=True)
        routes[u] = ok(u, f"# {p}\n\n## Widget {p}\n\nwidget text\n")
    monkeypatch.setattr(dl, "HUBS", {"code": (), "api": ()})
    monkeypatch.setattr(dl, "http_get", SlowFetch(routes))
    rc = dl.main(["find", "widget", "--site", "code", "--deep", "5", "--json", "--cache-dir", str(tmp_path)])
    out, err = capsys.readouterr()
    assert rc == 0 and 1 < peak[0] <= dl.FETCH_WORKERS
    assert "not searched: code/settings" in err and "searched 4 pages" in err
    searched = err.split("searched 4 pages: ")[1].split()
    assert searched == [f"code/{p}" for p in paths[:-1]]  # input order, not completion order
