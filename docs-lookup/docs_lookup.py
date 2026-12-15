#!/usr/bin/env python3
"""Look up the Claude API and Claude Code documentation as markdown, fetched on the day.

Both doc sites serve every page as markdown at `<page>.md` and publish an `llms.txt` index.
This tool searches those indexes, fetches pages, and prints whole sections with the fields
a citation needs: title, url, section, retrieved. Standard library only.

    docs_lookup.py find <words...> [--site api|code] [--deep N]
    docs_lookup.py get <site> <path> [--grep PATTERN]
    docs_lookup.py section <site> <path> <heading>
    docs_lookup.py search <site> <path> <words...>
    docs_lookup.py diff <site> <path>

It fails loudly: a 404, an HTML page, an empty body or a "Page Not Found" page is an error
with a non-zero exit, never an empty answer. A grep or search with no hit exits 1 and prints
the page outline, because no match is not evidence that the docs do not say something.
"""
from __future__ import annotations

import argparse
import base64
import dataclasses
import datetime as dt
import difflib
import http.client
import json
import math
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter

# ---------------------------------------------------------------------------
# Sites. Everything a caller should not need to know about URLs lives here.
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Site:
    key: str
    name: str
    host: str
    index_url: str
    page_prefix: str  # path prefix of an English page on the host, ends with "/"


SITES = {
    "api": Site("api", "Claude API", "platform.claude.com",
                "https://platform.claude.com/llms.txt", "/docs/en/"),
    "code": Site("code", "Claude Code", "code.claude.com",
                 "https://code.claude.com/docs/llms.txt", "/docs/en/"),
}
# Pages that hold facts filed under titles nobody would search for: `memory` documents
# .claude/rules and `paths` frontmatter, `mcp` says what -p loads. `find --deep` always ranks
# their sections too, because ranking pages by index title alone missed both (certprep,
# 2026-12-15: 2 of 7 known-answer queries). A hub missing from the day's index is skipped
# with a warning, so a renamed page shows up instead of silently dropping out.
HUBS = {
    "code": ("memory", "settings", "settings-reference", "permissions", "permission-modes",
             "mcp", "headless", "cli-reference", "hooks", "sub-agents", "skills",
             "agent-sdk/permissions"),
    "api": ("api/rate-limits", "api/errors", "build-with-claude/prompt-caching",
            "build-with-claude/refusals-and-fallback", "build-with-claude/handling-stop-reasons",
            "build-with-claude/compaction", "build-with-claude/compaction-on-demand",
            "build-with-claude/compaction-threshold", "build-with-claude/context-editing",
            "build-with-claude/batch-processing", "manage-claude/api-and-data-retention",
            "models/overview"),
}

# The platform index files about 720 generated endpoint pages (api/beta/..., api/organization/...)
# under the heading "API Reference"; the dozen hand-written guides sit under "API reference",
# lower-case r. The endpoint pages match words like "rate_limits" or "deny" but describe
# schemas, not behaviour, so they rank at REFERENCE_WEIGHT. If the heading is renamed this
# stops matching and they simply rank at full weight again: noisier, never hidden.
REFERENCE_GROUP = "API Reference"
REFERENCE_WEIGHT = 0.3
SITE_ALIASES = {"api": "api", "platform": "api", "code": "code", "cc": "code",
                "claude-code": "code"}

USER_AGENT = "docs-lookup/1.0 (python-urllib)"
TIMEOUT = 30


class LookupError_(Exception):
    """A failure the caller must see. Exit code 2."""


def resolve_site(name: str) -> Site:
    key = SITE_ALIASES.get(name.lower())
    if not key:
        raise LookupError_(f"unknown site {name!r}: use 'api' (platform.claude.com) "
                           f"or 'code' (code.claude.com)")
    return SITES[key]


def site_for_host(host: str) -> Site | None:
    return next((s for s in SITES.values() if s.host == host), None)


def normalise_path(site: Site, raw: str) -> tuple[Site, str]:
    """Accept a full URL, '/docs/en/x.md', 'en/x', 'x' or 'x#anchor'; return (site, 'x')."""
    raw = raw.strip()
    if raw.startswith(("http://", "https://")):
        parsed = urllib.parse.urlsplit(raw)
        found = site_for_host(parsed.netloc)
        if not found:
            raise LookupError_(f"{parsed.netloc} is not one of the doc sites "
                               f"({', '.join(s.host for s in SITES.values())})")
        site, raw = found, parsed.path
    raw = raw.split("#", 1)[0].split("?", 1)[0]
    for prefix in (site.page_prefix, "/docs/", "docs/en/", "/en/", "en/", "/"):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
            break
    if raw.endswith(".md"):
        raw = raw[:-3]
    raw = raw.strip("/")
    if not raw or not re.fullmatch(r"[A-Za-z0-9._/-]+", raw) or ".." in raw.split("/"):
        raise LookupError_(f"not a doc page path: {raw!r}")
    return site, raw


def page_url(site: Site, path: str, *, md: bool = False) -> str:
    return f"https://{site.host}{site.page_prefix}{path}{'.md' if md else ''}"


def path_from_url(url: str) -> tuple[Site, str] | None:
    parsed = urllib.parse.urlsplit(url)
    site = site_for_host(parsed.netloc)
    if not site or not parsed.path.startswith(site.page_prefix):
        return None
    path = parsed.path[len(site.page_prefix):]
    if path.endswith(".md"):
        path = path[:-3]
    return (site, path.strip("/")) if path.strip("/") else None


# ---------------------------------------------------------------------------
# Fetching. One function, so tests can replace it.
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class Fetched:
    url: str        # the URL that was asked for
    final_url: str  # after redirects
    status: int
    content_type: str
    body: str


MAX_REDIRECTS = 5


def _connection(host: str) -> http.client.HTTPSConnection:
    """HTTPS to one of the doc hosts, through an http:// proxy (CONNECT) when https_proxy applies.

    http.client rather than urllib: it can only speak HTTPS to the host it is given, so a
    redirect cannot take a fetch to another scheme or host without the check in http_get.
    TLS is negotiated with the doc host even through a proxy, so its certificate is verified.
    """
    proxy = urllib.request.getproxies().get("https")
    if proxy and not urllib.request.proxy_bypass(host):
        u = urllib.parse.urlsplit(proxy if "://" in proxy else f"http://{proxy}")
        if u.scheme != "http" or not u.hostname:
            raise LookupError_(f"unsupported https_proxy {u.scheme}://{u.hostname}: only an "
                               "http:// proxy (CONNECT) is supported")
        conn = http.client.HTTPSConnection(u.hostname, u.port or 80, timeout=TIMEOUT)
        headers = {}
        if u.username:
            cred = f"{urllib.parse.unquote(u.username)}:{urllib.parse.unquote(u.password or '')}"
            headers["Proxy-Authorization"] = "Basic " + base64.b64encode(cred.encode()).decode()
        conn.set_tunnel(host, 443, headers=headers)
        return conn
    return http.client.HTTPSConnection(host, timeout=TIMEOUT)


def http_get(url: str) -> Fetched:
    """GET a doc URL, following redirects only to the two doc hosts over HTTPS."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        parts = urllib.parse.urlsplit(current)
        if parts.scheme != "https" or not site_for_host(parts.netloc):
            raise LookupError_(f"refusing to fetch {current}: not HTTPS on a doc host")
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        conn = _connection(parts.netloc)
        try:
            conn.request("GET", target, headers={"User-Agent": USER_AGENT,
                                                 "Accept": "text/markdown, text/plain"})
            response = conn.getresponse()
            body = response.read().decode("utf-8", errors="replace")
            status, ctype = response.status, response.getheader("Content-Type", "")
            location = response.getheader("Location")
        except (OSError, http.client.HTTPException) as e:
            raise LookupError_(f"could not fetch {current}: {e}") from e
        finally:
            conn.close()
        if status in (301, 302, 303, 307, 308) and location:
            current = urllib.parse.urljoin(current, location)
            continue
        return Fetched(url, current, status, ctype, body)
    raise LookupError_(f"more than {MAX_REDIRECTS} redirects from {url}")


def check_markdown(fetched: Fetched) -> str:
    """Return the body, or raise. Each failure says what it was, so nobody reads it as silence."""
    where = fetched.final_url
    if fetched.status == 404:
        raise LookupError_(f"404: no page at {where}. Find the current path with `find`.")
    if fetched.status != 200:
        raise LookupError_(f"HTTP {fetched.status} from {where}")
    body = fetched.body
    head = body.lstrip()[:200].lower()
    if "text/html" in fetched.content_type.lower() or head.startswith(("<!doctype", "<html")):
        raise LookupError_(f"{where} returned HTML, not markdown; the .md route may have moved")
    if not body.strip():
        raise LookupError_(f"{where} returned an empty body")
    if re.search(r"^# Page Not Found\s*$", body, re.M):
        raise LookupError_(f"{where} is a 'Page Not Found' page. Find the current path with `find`.")
    return body


# ---------------------------------------------------------------------------
# Cache: <dir>/<site>/<path>/<YYYY-MM-DD>.md, plus a redirect map per site.
# ---------------------------------------------------------------------------


def today() -> str:
    return dt.date.today().isoformat()


class Cache:
    def __init__(self, root: pathlib.Path):
        self.root = root

    def _dir(self, site: Site, path: str) -> pathlib.Path:
        return self.root / site.key / path

    def page_file(self, site: Site, path: str, day: str) -> pathlib.Path:
        return self._dir(site, path) / f"{day}.md"

    def copies(self, site: Site, path: str) -> list[pathlib.Path]:
        folder = self._dir(site, path)
        return sorted(folder.glob("????-??-??.md")) if folder.is_dir() else []

    def index_file(self, site: Site, day: str) -> pathlib.Path:
        return self.root / site.key / "_index" / f"{day}.txt"

    def _redirects_file(self, site: Site) -> pathlib.Path:
        return self.root / site.key / "_redirects.json"

    def redirects(self, site: Site) -> dict:
        f = self._redirects_file(site)
        return json.loads(f.read_text()) if f.exists() else {}

    def record_redirect(self, site: Site, old: str, new: str, day: str) -> None:
        data = self.redirects(site)
        data[old] = {"to": new, "seen": day}
        f = self._redirects_file(site)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data, indent=2, sort_keys=True))

    @staticmethod
    def write(target: pathlib.Path, text: str) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(target)
        if target.read_text(encoding="utf-8") != text:  # never trust a write blindly
            raise LookupError_(f"cache write to {target} did not read back")


def default_cache_dir() -> pathlib.Path:
    env = os.environ.get("DOCS_LOOKUP_CACHE")
    if env:
        return pathlib.Path(env).expanduser()
    base = os.environ.get("XDG_CACHE_HOME") or str(pathlib.Path.home() / ".cache")
    return pathlib.Path(base) / "docs-lookup"


# ---------------------------------------------------------------------------
# Pages: parse markdown into sections. Pure functions, no I/O.
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class Heading:
    level: int
    text: str
    line: int  # 0-based index into Page.lines
    anchor: str


@dataclasses.dataclass
class Page:
    site: Site
    path: str
    title: str
    retrieved: str
    lines: list[str]
    headings: list[Heading]
    redirected_from: str | None = None

    @property
    def url(self) -> str:
        return page_url(self.site, self.path)


def slugify(text: str) -> str:
    """The anchor the doc sites give a heading: lower case, punctuation dropped, spaces to '-'."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # keep link text only
    text = text.lower().replace("`", "")
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"\s+", "-", text.strip())


def strip_frontmatter(text: str) -> tuple[dict, list[str]]:
    lines = text.splitlines()
    meta: dict = {}
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                for entry in lines[1:i]:
                    m = re.match(r"^([A-Za-z_]+):\s*(.*)$", entry)
                    if m:
                        meta[m.group(1)] = m.group(2).strip().strip("'\"")
                return meta, lines[i + 1:]
    return meta, lines


def parse_page(site: Site, path: str, text: str, retrieved: str,
               redirected_from: str | None = None) -> Page:
    meta, lines = strip_frontmatter(text)
    headings: list[Heading] = []
    fence: str | None = None
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        m = re.match(r"^(`{3,}|~{3,})", stripped)
        if m:
            if fence is None:
                fence = m.group(1)[0] * 3
            elif stripped.startswith(fence):
                fence = None
            continue
        if fence:
            continue
        h = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if h:
            text_ = h.group(2).strip()
            headings.append(Heading(len(h.group(1)), text_, i, slugify(text_)))
    title = meta.get("title") or next((h.text for h in headings if h.level == 1), path)
    return Page(site, path, title, retrieved, lines, headings, redirected_from)


@dataclasses.dataclass
class Section:
    page: Page
    heading: Heading | None  # None = text before the first heading
    start: int               # first line (the heading line)
    end: int                 # exclusive: next heading of the same or higher level
    own_end: int             # exclusive: next heading of any level

    @property
    def name(self) -> str:
        return self.heading.text if self.heading else "(top of page)"

    @property
    def url(self) -> str:
        return self.page.url + (f"#{self.heading.anchor}" if self.heading and
                                self.heading.level > 1 else "")

    def trail(self) -> str:
        """Ancestor headings, for context: 'Tool-specific permission rules > Bash'."""
        if not self.heading:
            return self.name
        chain, level = [self.heading.text], self.heading.level
        for h in reversed([h for h in self.page.headings if h.line < self.heading.line]):
            if h.level < level and h.level > 1:
                chain.insert(0, h.text)
                level = h.level
        return " > ".join(chain)

    def text(self) -> str:
        return "\n".join(self.page.lines[self.start:self.end]).strip("\n")

    def own_text(self) -> str:
        return "\n".join(self.page.lines[self.start:self.own_end])


def sections(page: Page) -> list[Section]:
    out: list[Section] = []
    hs = page.headings
    first = hs[0].line if hs else len(page.lines)
    if any(line.strip() for line in page.lines[:first]):
        out.append(Section(page, None, 0, first, first))
    for i, h in enumerate(hs):
        own_end = hs[i + 1].line if i + 1 < len(hs) else len(page.lines)
        end = next((later.line for later in hs[i + 1:] if later.level <= h.level),
                   len(page.lines))
        out.append(Section(page, h, h.line, end, own_end))
    return out


def section_at(page: Page, line: int) -> Section:
    """The section of the nearest heading above a line."""
    candidates = [s for s in sections(page) if s.start <= line < s.own_end]
    return candidates[-1] if candidates else sections(page)[0]


def find_section(page: Page, query: str) -> Section:
    q = query.strip().lstrip("#").strip()
    secs = [s for s in sections(page) if s.heading]
    for test in (lambda s: s.heading.text.lower() == q.lower(),
                 lambda s: s.heading.anchor == slugify(q),
                 lambda s: q.lower() in s.heading.text.lower()):
        hits = [s for s in secs if test(s)]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            names = "\n  ".join(f"{'#' * s.heading.level} {s.heading.text}" for s in hits)
            raise LookupError_(f"{len(hits)} headings match {query!r}; give the exact one:\n  {names}")
    raise LookupError_(f"no heading matches {query!r} on {page.url}. Outline:\n" + outline(page))


LINK = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def doc_links(sec: Section) -> list[str]:
    """Doc pages this section points to, as citable URLs (anchors kept, .md dropped)."""
    seen: list[str] = []
    base = page_url(sec.page.site, sec.page.path)
    for target in LINK.findall(sec.text()):
        if target.startswith("#"):
            url = base + target
        else:
            url = urllib.parse.urljoin(page_url(sec.page.site, sec.page.path, md=True), target)
        parsed = urllib.parse.urlsplit(url)
        if not site_for_host(parsed.netloc) or "/docs/" not in parsed.path:
            continue
        path = parsed.path[:-3] if parsed.path.endswith(".md") else parsed.path
        url = urllib.parse.urlunsplit(("https", parsed.netloc, path, "", parsed.fragment))
        if url != sec.url and url not in seen:
            seen.append(url)
    return seen


def outline(page: Page) -> str:
    return "\n".join(f"{'  ' * (h.level - 1)}{h.text}  (#{h.anchor})" for h in page.headings)


# ---------------------------------------------------------------------------
# Ranking: BM25 over sections or index entries. No model, no embeddings.
# ---------------------------------------------------------------------------

STOPWORDS = {"a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
             "from", "how", "i", "if", "in", "into", "is", "it", "its", "of", "on", "or",
             "that", "the", "this", "to", "was", "what", "when", "where", "which", "who",
             "why", "will", "with", "you", "your"}
SUFFIXES = ("ations", "ation", "ings", "ing", "als", "al", "ies", "ied", "ed", "es", "s", "e")


def stem(word: str) -> str:
    """Crude suffix stripping so approve/approval/approved meet. Not a real stemmer."""
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> list[str]:
    out: list[str] = []
    for raw in re.findall(r"[A-Za-z][A-Za-z0-9_]*|\d[\w.]*", text):
        parts = [raw] + re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", raw) + raw.split("_")
        for part in dict.fromkeys(p.lower() for p in parts if p):
            if part not in STOPWORDS and len(part) > 1:
                out.append(stem(part))
    return out


def bm25(query: str, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    q = list(dict.fromkeys(tokens(query)))
    n = len(docs)
    if not q or not n:
        return [0.0] * n
    avg = sum(len(d) for d in docs) / n or 1.0
    df = Counter(t for d in docs for t in set(d))
    scores = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for t in q:
            if tf[t]:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scores.append(s)
    return scores


def section_tokens(sec: Section) -> list[str]:
    head = sec.heading.text if sec.heading else ""
    return tokens(head) * 3 + tokens(sec.trail()) + tokens(sec.own_text())


def rank_sections(query: str, secs: list[Section], limit: int,
                  weights: dict[tuple[str, str], float] | None = None) -> list[tuple[float, Section]]:
    scores = bm25(query, [section_tokens(s) for s in secs])
    if weights:
        scores = [sc * weights.get((s.page.site.key, s.page.path), 1.0)
                  for sc, s in zip(scores, secs, strict=True)]
    ranked = sorted(zip(scores, secs, strict=True), key=lambda p: -p[0])
    return [(score, s) for score, s in ranked if score > 0][:limit]


# ---------------------------------------------------------------------------
# Index: llms.txt entries.
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class Entry:
    site: Site
    path: str
    title: str
    description: str
    group: str

    @property
    def weight(self) -> float:
        return REFERENCE_WEIGHT if self.group == REFERENCE_GROUP else 1.0


ENTRY = re.compile(r"^\s*-\s*\[(?P<title>[^\]]+)\]\((?P<url>https?://[^)\s]+)\)"
                   r"(?:\s*(?::|-|—)\s*(?P<desc>.*))?\s*$")


def parse_index(site: Site, text: str) -> list[Entry]:
    entries, group = [], ""
    for line in text.splitlines():
        h = re.match(r"^#{2,6}\s+(.+)$", line)
        if h:
            group = h.group(1).strip()
            continue
        m = ENTRY.match(line)
        if not m:
            continue
        located = path_from_url(m.group("url"))
        if not located or located[0].key != site.key:
            continue
        entries.append(Entry(site, located[1], m.group("title").strip(),
                             (m.group("desc") or "").strip(), group))
    return entries


# ---------------------------------------------------------------------------
# The lookups. Each returns data; printing is separate.
# ---------------------------------------------------------------------------


class Docs:
    def __init__(self, cache: Cache, refresh: bool = False, fetch=None):
        self.cache = cache
        self.refresh = refresh
        self.fetch = fetch or http_get

    def index(self, site: Site) -> list[Entry]:
        day = today()
        f = self.cache.index_file(site, day)
        if f.exists() and not self.refresh:
            text = f.read_text(encoding="utf-8")
        else:
            text = check_markdown(self.fetch(site.index_url))
            self.cache.write(f, text)
        entries = parse_index(site, text)
        if not entries:
            raise LookupError_(f"{site.index_url} parsed to zero entries; its format has changed")
        return entries

    def page(self, site: Site, path: str) -> Page:
        day = today()
        alias = self.cache.redirects(site).get(path)
        if alias and alias.get("seen") == day and not self.refresh:
            moved_from, path = path, alias["to"]
        else:
            moved_from = None
        f = self.cache.page_file(site, path, day)
        if f.exists() and not self.refresh:
            return parse_page(site, path, f.read_text(encoding="utf-8"), day, moved_from)
        fetched = self.fetch(page_url(site, path, md=True))
        body = check_markdown(fetched)
        located = path_from_url(fetched.final_url)
        if located and located[1] != path:
            final_site, final_path = located
            self.cache.record_redirect(site, path, final_path, day)
            moved_from, site, path = path, final_site, final_path
        self.cache.write(self.cache.page_file(site, path, day), body)
        return parse_page(site, path, body, day, moved_from)


def grep_sections(page: Page, pattern: str, ignore_case: bool = True
                  ) -> list[tuple[Section, list[str]]]:
    try:
        rx = re.compile(pattern, re.I if ignore_case else 0)
    except re.error as e:
        raise LookupError_(f"bad --grep pattern {pattern!r}: {e}") from e
    hits: dict[int, tuple[Section, list[str]]] = {}
    for i, line in enumerate(page.lines):
        if rx.search(line):
            sec = section_at(page, i)
            hits.setdefault(sec.start, (sec, []))[1].append(line.strip())
    # A hit inside a subsection already printed in full by its parent is not repeated.
    chosen = sorted(hits.values(), key=lambda p: p[0].start)
    kept: list[tuple[Section, list[str]]] = []
    for sec, lines in chosen:
        parent = next((k for k in kept if k[0].start <= sec.start < k[0].end), None)
        if parent:
            parent[1].extend(lines)
        else:
            kept.append((sec, lines))
    return kept


# ---------------------------------------------------------------------------
# Output.
# ---------------------------------------------------------------------------


def citation(sec: Section, matched: list[str] | None = None, score: float | None = None) -> dict:
    record = {"title": sec.page.title, "url": sec.url, "section": sec.trail(),
              "retrieved": sec.page.retrieved, "links": doc_links(sec), "text": sec.text()}
    if sec.page.redirected_from:
        record["redirected_from"] = page_url(sec.page.site, sec.page.redirected_from)
    if matched is not None:
        record["matched"] = matched
    if score is not None:
        record["score"] = round(score, 2)
    return record


def print_record(r: dict) -> None:
    print(f"== {r['section']}")
    for key in ("title", "url", "section", "retrieved", "redirected_from", "score"):
        if key in r:
            print(f"{key}: {r[key]}")
    for line in r.get("matched", []):
        print(f"matched: {line}")
    for link in r["links"]:
        print(f"link: {link}")
    print("---")
    print(r["text"])
    print()


def page_header(page: Page) -> None:
    print(f"title: {page.title}\nurl: {page.url}\nretrieved: {page.retrieved}")
    if page.redirected_from:
        print(f"redirected_from: {page_url(page.site, page.redirected_from)}")


def emit(records: list[dict], as_json: bool) -> None:
    if as_json:
        print(json.dumps(records, indent=2, ensure_ascii=False))
    else:
        for r in records:
            print_record(r)


def no_hits(page: Page, what: str, as_json: bool) -> int:
    """Exit 1 with the outline. Under --json, stdout stays valid JSON (an empty list) and the
    advice goes to stderr, so a script cannot mistake the prose for a result."""
    message = (f"no section matches {what} on {page.url} (retrieved {page.retrieved}).\n"
               f"This is NOT evidence the page does not say it: paraphrase, a qualifier or a "
               f"linked page can hold the answer. Read the candidate sections in this outline:\n"
               f"\n{outline(page)}")
    if as_json:
        print("[]")
        print(message, file=sys.stderr)
    else:
        print(message)
    return 1


# ---------------------------------------------------------------------------
# Commands.
# ---------------------------------------------------------------------------


def cmd_find(docs: Docs, args) -> int:
    sites = [resolve_site(args.site)] if args.site else list(SITES.values())
    entries = [e for s in sites for e in docs.index(s)]
    docs_tokens = [tokens(e.title) * 3 + tokens(e.description) + tokens(e.path.replace("/", " "))
                   + tokens(e.group) for e in entries]
    scores = [sc * e.weight for sc, e in
              zip(bm25(" ".join(args.words), docs_tokens), entries, strict=True)]
    ranked = [(sc, e) for sc, e in sorted(zip(scores, entries, strict=True),
                                          key=lambda p: -p[0]) if sc > 0][: args.limit]
    if not ranked:
        print(f"no index entry matches {' '.join(args.words)!r}; try other words "
              f"(the index holds titles and one-line descriptions only).")
        return 1
    if args.json and not args.deep:
        print(json.dumps([{"site": e.site.key, "path": e.path, "title": e.title,
                           "description": e.description, "url": page_url(e.site, e.path),
                           "retrieved": today()} for _, e in ranked], indent=2,
                         ensure_ascii=False))
    elif not args.deep:
        print(f"retrieved: {today()}")
        for _, e in ranked:
            desc = f": {e.description}" if e.description else ""
            print(f"{e.site.key:<5} {e.path}  {e.title}{desc}")
    if args.deep:
        pages = deep_pages(docs, sites, entries, [e for _, e in ranked[: args.deep]])
        secs = [s for p in pages for s in sections(p)]
        weights = {(e.site.key, e.path): e.weight for e in entries if e.weight != 1.0}
        top = rank_sections(" ".join(args.words), secs, args.limit, weights)
        emit([citation(s, score=sc) for sc, s in top], args.json)
    return 0


def deep_pages(docs: Docs, sites: list[Site], entries: list[Entry], top: list[Entry]) -> list[Page]:
    """The top index hits plus each site's hub pages, fetched. Says on stderr what was searched,
    because a ranked answer is only as good as the pages it was ranked over."""
    listed = {(e.site.key, e.path) for e in entries}
    wanted = [(e.site, e.path) for e in top]
    for site in sites:
        for hub in HUBS[site.key]:
            if (site.key, hub) not in listed:
                print(f"warning: hub page {site.key}/{hub} is not in today's index; skipped "
                      f"(renamed? update HUBS)", file=sys.stderr)
            elif (site, hub) not in wanted:
                wanted.append((site, hub))
    pages, failed = [], []
    for site, path in wanted:
        try:
            pages.append(docs.page(site, path))
        except LookupError_ as e:
            failed.append(f"{site.key}/{path}: {e}")
    for line in failed:
        print(f"warning: not searched: {line}", file=sys.stderr)
    if not pages:
        raise LookupError_("no candidate page could be fetched")
    print(f"searched {len(pages)} pages: " + " ".join(f"{p.site.key}/{p.path}" for p in pages),
          file=sys.stderr)
    return pages


def cmd_get(docs: Docs, args) -> int:
    site, path = normalise_path(resolve_site(args.site), args.path)
    page = docs.page(site, path)
    if args.grep:
        found = grep_sections(page, args.grep, ignore_case=not args.case_sensitive)
        if not found:
            return no_hits(page, f"--grep {args.grep!r}", args.json)
        emit([citation(s, matched=m) for s, m in found], args.json)
        return 0
    if args.json:
        print(json.dumps({"title": page.title, "url": page.url, "retrieved": page.retrieved,
                          "redirected_from": page.redirected_from and
                          page_url(page.site, page.redirected_from),
                          "outline": [{"level": h.level, "heading": h.text,
                                       "url": f"{page.url}#{h.anchor}"} for h in page.headings]},
                         indent=2, ensure_ascii=False))
    else:
        page_header(page)
        print("---")
        print(outline(page))
    return 0


def cmd_section(docs: Docs, args) -> int:
    site, path = normalise_path(resolve_site(args.site), args.path)
    page = docs.page(site, path)
    emit([citation(find_section(page, args.heading))], args.json)
    return 0


def cmd_search(docs: Docs, args) -> int:
    site, path = normalise_path(resolve_site(args.site), args.path)
    page = docs.page(site, path)
    top = rank_sections(" ".join(args.words), sections(page), args.limit)
    if not top:
        return no_hits(page, repr(" ".join(args.words)), args.json)
    emit([citation(s, score=sc) for sc, s in top], args.json)
    return 0


def cmd_diff(docs: Docs, args) -> int:
    site, path = normalise_path(resolve_site(args.site), args.path)
    page = docs.page(site, path)  # makes sure today's copy exists, following redirects
    copies = docs.cache.copies(page.site, page.path)
    if len(copies) < 2:
        print(f"only one saved copy of {page.url} ({page.retrieved}); nothing to compare yet")
        return 0
    old, new = copies[-2], copies[-1]
    diff = list(difflib.unified_diff(old.read_text(encoding="utf-8").splitlines(),
                                     new.read_text(encoding="utf-8").splitlines(),
                                     fromfile=f"{page.url} {old.stem}",
                                     tofile=f"{page.url} {new.stem}", lineterm=""))
    print("\n".join(diff) if diff else f"no change between {old.stem} and {new.stem}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--cache-dir", type=pathlib.Path, default=None,
                        help="where dated copies go (default $DOCS_LOOKUP_CACHE or "
                             "~/.cache/docs-lookup)")
    common.add_argument("--refresh", action="store_true", help="refetch even if fetched today")
    common.add_argument("--json", action="store_true", help="machine-readable output")

    p = argparse.ArgumentParser(prog="docs_lookup.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)

    f = sub.add_parser("find", parents=[common], help="search both llms.txt indexes")
    f.add_argument("words", nargs="+")
    f.add_argument("--site", help="api or code (default both)")
    f.add_argument("--limit", type=int, default=10)
    f.add_argument("--deep", type=int, default=0, metavar="N",
                   help="fetch the top N pages and rank their sections too")
    f.set_defaults(run=cmd_find)

    g = sub.add_parser("get", parents=[common], help="outline of a page, or sections matching --grep")
    g.add_argument("site")
    g.add_argument("path")
    g.add_argument("--grep", metavar="PATTERN", help="regex; prints each whole matching section")
    g.add_argument("--case-sensitive", action="store_true")
    g.set_defaults(run=cmd_get)

    s = sub.add_parser("section", parents=[common], help="print one section by heading or anchor")
    s.add_argument("site")
    s.add_argument("path")
    s.add_argument("heading")
    s.set_defaults(run=cmd_section)

    r = sub.add_parser("search", parents=[common], help="rank one page's sections by keywords")
    r.add_argument("site")
    r.add_argument("path")
    r.add_argument("words", nargs="+")
    r.add_argument("--limit", type=int, default=3)
    r.set_defaults(run=cmd_search)

    d = sub.add_parser("diff", parents=[common], help="today's copy against the last saved one")
    d.add_argument("site")
    d.add_argument("path")
    d.set_defaults(run=cmd_diff)
    return p


PAGE_COMMANDS = ("get", "section", "search", "diff")


def infer_site(argv: list[str]) -> list[str]:
    """`get https://code.claude.com/docs/en/memory.md` works without the site: the URL names it."""
    for i, arg in enumerate(argv):
        if arg in PAGE_COMMANDS:
            nxt = argv[i + 1] if i + 1 < len(argv) else ""
            if nxt.startswith(("http://", "https://")):
                found = site_for_host(urllib.parse.urlsplit(nxt).netloc)
                if found:
                    return argv[: i + 1] + [found.key] + argv[i + 1:]
            break
    return argv


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(infer_site(list(sys.argv[1:] if argv is None else argv)))
    docs = Docs(Cache(args.cache_dir or default_cache_dir()), refresh=args.refresh)
    try:
        return args.run(docs, args)
    except LookupError_ as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
