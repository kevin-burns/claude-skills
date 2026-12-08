#!/usr/bin/env python3
"""tofu-registry: a CLI over the OpenTofu Registry's documentation API.

Reads https://api.opentofu.org/registry/docs, fetches the JSON or markdown it serves,
and returns only the slice that was asked for. No HTML, no page scraping.

One data plane, unlike Terraform's: the OpenTofu docs API serves module variables and
outputs AND every provider's resource and data-source documentation, so a resource's
arguments need no `tofu` CLI and no schema dump. The price is that resource arguments
come from markdown, not a typed schema: this tool reports what the doc STATES (name,
Required/Optional, description) and never infers a type the doc does not give.

Examples:
  tofu_registry.py search vpc --type module
  tofu_registry.py versions terraform-aws-modules/vpc/aws
  tofu_registry.py inspect-module terraform-aws-modules/vpc/aws --fields inputs --filter name~cidr
  tofu_registry.py inspect-module 'terraform-aws-modules/vpc/aws/6.9.0//vpc-endpoints'
  tofu_registry.py inspect-resource aws_vpc --section arguments
  tofu_registry.py inspect-resource azurerm_storage_account --filter name~network --block network_rules
  tofu_registry.py inspect-resource aws_vpc --data-source

Exit codes: 0 ok | 1 not-found | 2 usage | 3 network/registry error.
"""
from __future__ import annotations

import argparse
import base64
import difflib
import hashlib
import http.client
import json
import math
import re
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

API_HOST = "api.opentofu.org"
API_ROOT = "/registry/docs"
DEFAULT_CACHE = Path.home() / ".cache" / "tofu-registry"
# 4 is separate from 1 on purpose: "not in the offline cache" must never read as "does not
# exist in the registry", which is the conclusion an agent draws from a not-found.
EXIT_OK, EXIT_NOT_FOUND, EXIT_USAGE, EXIT_NET, EXIT_NOT_CACHED = 0, 1, 2, 3, 4
SEARCH_CAP = 10  # the API returns at most 10 results and ignores any limit parameter

# Resource-type prefix -> provider address, for hashicorp/ providers only (each confirmed
# to exist in the OpenTofu Registry on 2026-12-08). Every other provider needs --provider:
# guessing hashicorp/<prefix> for cloudflare_ or datadog_ would fetch the wrong provider.
_HASHICORP = ["aws", "azurerm", "azuread", "google", "kubernetes", "helm", "random", "null",
              "tls", "local", "vault", "consul", "vsphere", "time", "archive", "dns",
              "cloudinit", "nomad", "tfe", "hcp", "ad", "boundary", "template", "http",
              "external"]
PREFIX_PROVIDER = {f"{n}_": f"hashicorp/{n}" for n in _HASHICORP}
EXACT_PROVIDER = {"http": "hashicorp/http", "external": "hashicorp/external"}

SEARCH_TYPES = {
    "module": "module", "provider": "provider", "resource": "provider/resource",
    "datasource": "provider/datasource", "function": "provider/function",
    "guide": "provider/guide",
}


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")


def check_names(*names: str) -> None:
    """Every segment that goes into a URL path. A space or a slash here would change the
    request rather than fail it, so it is refused before anything is fetched."""
    for n in names:
        if not _NAME.fullmatch(n or ""):
            raise RegistryError(f"not a valid registry name: {n!r}", EXIT_USAGE)


class RegistryError(Exception):
    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code


# ---------- I/O: the only part that touches the network or the disk ----------

def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _age_hours(retrieved_at: str | None) -> float | None:
    try:
        then = datetime.strptime(retrieved_at or "", "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=UTC)
    except ValueError:
        return None
    return (datetime.now(UTC) - then).total_seconds() / 3600


def _cache_key(path: str) -> str:
    """Readable slug plus a hash of the exact path. The slug alone is lossy ('/' and '_'
    both become '_'), so modules/a/b_c/d and modules/a/b/c_d would share a file; the hash
    keeps every distinct request in its own entry. The slug is only for a human reading
    the cache directory, and it can never contain a path separator."""
    slug = re.sub(r"[^A-Za-z0-9._=&-]", "-",
                  path.strip("/").replace("/", "_").replace("?", "__"))[:120]
    return f"{slug}.{hashlib.sha256(path.encode('utf-8')).hexdigest()[:16]}"


def _connection() -> http.client.HTTPSConnection:
    """HTTPS to API_HOST, through an http:// proxy from https_proxy when one applies.

    The proxy only carries a CONNECT tunnel: TLS is still negotiated with API_HOST and its
    certificate is still verified, because http.client uses the tunnel host as the server
    name. Proxy settings come from the environment, read the same way urllib reads them.
    """
    proxy = urllib.request.getproxies().get("https")
    if proxy and not urllib.request.proxy_bypass(API_HOST):
        u = urllib.parse.urlsplit(proxy if "://" in proxy else f"http://{proxy}")
        if u.scheme != "http" or not u.hostname:
            raise RegistryError(f"unsupported https_proxy {u.scheme}://{u.hostname}: only an "
                                "http:// proxy (CONNECT) is supported", EXIT_USAGE)
        conn = http.client.HTTPSConnection(u.hostname, u.port or 80, timeout=20)
        headers = {}
        if u.username:
            cred = f"{urllib.parse.unquote(u.username)}:{urllib.parse.unquote(u.password or '')}"
            headers["Proxy-Authorization"] = "Basic " + base64.b64encode(cred.encode()).decode()
        conn.set_tunnel(API_HOST, 443, headers=headers)
        return conn
    return http.client.HTTPSConnection(API_HOST, timeout=20)


class Fetcher:
    """Fetch API paths through an on-disk snapshot cache.

    A versioned path is immutable and never expires. A moving path (search, an unversioned
    index) carries a TTL; past it the payload is re-fetched, except under --offline, which
    serves it and reports its age.
    """

    def __init__(self, cache_dir: Path, *, offline: bool, refresh: bool, max_age_h: float):
        self.cache_dir, self.offline, self.refresh, self.max_age_h = (
            cache_dir, offline, refresh, max_age_h)
        self.write_errors: list[str] = []

    @staticmethod
    def _read(cache_file: Path) -> dict | None:
        """A cache entry, or None when it is missing, unreadable or not one of ours. A bad
        entry is treated as absent (and overwritten on the next fetch), never as an error."""
        try:
            env = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return env if isinstance(env, dict) and "body" in env else None

    def get(self, path: str, *, moving: bool, as_json: bool = True):
        """Return (body, provenance). path is relative to /registry/docs, query included."""
        url = f"https://{API_HOST}{API_ROOT}/{path.lstrip('/')}"
        cache_file = self.cache_dir / (_cache_key(path) + ".json")
        ttl = self.max_age_h if moving else None

        stale = None
        env = None if self.refresh else self._read(cache_file)
        if env is not None:
            age = _age_hours(env.get("retrieved_at"))
            expired = ttl is not None and (age is None or age > ttl)
            if not expired or self.offline:
                return env["body"], {"source_url": env.get("source_url", url),
                                     "source_kind": "opentofu_registry_docs_api",
                                     "retrieved_at": env.get("retrieved_at"), "cached": True,
                                     "age_hours": None if age is None else round(age, 1),
                                     "moving": moving}
            stale = env
        if self.offline:
            raise RegistryError(f"offline: {url} is not in the cache (this says nothing about "
                                "whether it exists in the registry)", EXIT_NOT_CACHED)

        status, raw = self._http_get(f"{API_ROOT}/{path.lstrip('/')}", url, stale)
        if status == 404:
            raise RegistryError(f"registry returned HTTP 404 for {url}", EXIT_NOT_FOUND)
        if status != 200:
            raise RegistryError(f"registry returned HTTP {status} for {url}: {raw[:200]}",
                                EXIT_NET)
        try:
            body = json.loads(raw) if as_json else raw
        except json.JSONDecodeError as e:
            raise RegistryError(f"registry returned invalid JSON for {url}: {e}", EXIT_NET) from e

        retrieved = _now()
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = cache_file.with_suffix(f".{_now().replace(':', '')}.tmp")
            tmp.write_text(json.dumps({"source_url": url, "retrieved_at": retrieved,
                                       "body": body}), encoding="utf-8")
            tmp.replace(cache_file)  # atomic, so a concurrent reader never sees half a file
        except OSError as e:
            self.write_errors.append(f"could not write the cache ({e}); the result is live "
                                     "but will not be available offline")
        return body, {"source_url": url, "source_kind": "opentofu_registry_docs_api",
                      "retrieved_at": retrieved, "cached": False, "age_hours": 0.0,
                      "moving": moving}

    @staticmethod
    def _http_get(path: str, url: str, stale: dict | None) -> tuple[int, str]:
        # http.client rather than urllib: it can only speak HTTPS to the one host, so a
        # file:// or redirected scheme is structurally impossible (bandit B310).
        conn = _connection()
        try:
            conn.request("GET", path, headers={"Accept": "application/json, text/markdown",
                                               "User-Agent": "tofu-registry-cli"})
            resp = conn.getresponse()
            return resp.status, resp.read().decode("utf-8", errors="replace")
        except (OSError, http.client.HTTPException) as e:
            hint = (f"; a cached copy from {stale.get('retrieved_at')} is past its TTL, "
                    "pass --offline to use it anyway" if stale else "")
            if conn.host != API_HOST:
                hint = f" (via proxy {conn.host}:{conn.port} from https_proxy)" + hint
            raise RegistryError(f"failed to fetch {url}: {e}{hint}", EXIT_NET) from e
        finally:
            conn.close()


# ---------- translation: pure functions over the API's payloads ----------

_SEMVER = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?")


def _semver_key(v: str):
    m = _SEMVER.fullmatch(v or "")
    if not m:
        return None
    major, minor, patch, pre = m.groups()
    return (int(major), int(minor), int(patch), pre is None, pre or "")


def has_stable(versions: list[dict]) -> bool:
    return any((k := _semver_key(v.get("id", ""))) and k[3] for v in versions)


def latest_version(versions: list[dict]) -> str | None:
    """Highest stable version by semver. The API lists newest-first today, but a backport
    patch published after a newer major would sit first, so order is not trusted."""
    ids = [v.get("id", "") for v in versions]
    stable = [i for i in ids if (k := _semver_key(i)) and k[3]]
    pool = stable or [i for i in ids if _semver_key(i)]
    return max(pool, key=_semver_key) if pool else None


def norm_version(v: str | None) -> str | None:
    """'6.9.0', 'v6.9.0', 'V6.9.0' -> 'v6.9.0'; 'latest' or empty -> None (resolve it)."""
    if not v or v.strip().lower() == "latest":
        return None
    v = v.strip()
    return "v" + v[1:] if v[:1] in "vV" else f"v{v}"


def type_str(t) -> str | None:
    """A module variable's type as the API gives it (cty's JSON form) -> HCL spelling.
    "string" -> string; ["list","string"] -> list(string); ["object",{...}] -> object({...})."""
    if t == "dynamic":
        return "any"  # cty calls it dynamic; HCL type constraints spell it any
    if t is None or isinstance(t, str):
        return t
    if isinstance(t, list) and len(t) == 2 and t[0] in ("list", "set", "map"):
        return f"{t[0]}({type_str(t[1])})"
    if isinstance(t, list) and len(t) >= 2 and t[0] == "object" and isinstance(t[1], dict):
        opt = set(t[2]) if len(t) > 2 and isinstance(t[2], list) else set()
        inner = ", ".join(f"{k} = optional({type_str(v)})" if k in opt else f"{k} = {type_str(v)}"
                          for k, v in t[1].items())
        return f"object({{{inner}}})"
    if isinstance(t, list) and len(t) == 2 and t[0] == "tuple" and isinstance(t[1], list):
        return "tuple([" + ", ".join(type_str(x) or "" for x in t[1]) + "])"
    return json.dumps(t)


def search_view(results: list, type_filter: str | None, limit: int) -> list:
    wanted = SEARCH_TYPES.get(type_filter) if type_filter else None
    out, seen = [], set()
    for r in results:
        if wanted and r.get("type") != wanted:
            continue
        if r.get("id") in seen:
            continue  # the API sometimes returns the same entry twice
        seen.add(r.get("id"))
        out.append({"type": r.get("type"), "address": r.get("addr"),
                    "id": r.get("id"), "version": r.get("version"),
                    "title": r.get("title"),
                    "description": (r.get("description") or "").strip() or None})
    return out[:limit]


def parse_module_target(target: str) -> dict:
    """'namespace/name/target_system[/version][//submodule]' -> parts."""
    mod, _, sub = target.strip("/").partition("//")
    parts = mod.strip("/").split("/")
    parts[:3] = [x.lower() for x in parts[:3]]  # registry addresses are case-insensitive
    if len(parts) == 4 and parts[3].lower() == "latest":
        parts = parts[:3]
    if len(parts) not in (3, 4) or not all(parts):
        raise RegistryError("module must be 'namespace/name/target_system[/version][//submodule]'"
                            f", got '{target}'", EXIT_USAGE)
    check_names(*parts)
    if sub:
        check_names(*sub.strip("/").split("/"))
    return {"namespace": parts[0], "name": parts[1], "target_system": parts[2],
            "version": norm_version(parts[3]) if len(parts) == 4 else None,
            "submodule": sub.strip("/") or None}


def check_filter(flt: str | None) -> None:
    if flt and "~" in flt and not re.match(r"\s*name\s*~", flt):
        raise RegistryError(f"--filter supports only 'name~<text>' or a bare substring, got "
                            f"{flt!r}", EXIT_USAGE)


def _apply_filter(items: list, flt: str | None) -> list:
    if not flt:
        return items
    check_filter(flt)
    m = re.match(r"\s*name\s*~\s*(.+)$", flt)
    needle = (m.group(1) if m else flt).strip().lower()
    return [i for i in items if needle in (i.get("name") or "").lower()]


def module_view(body: dict, sub: str | None) -> dict:
    """Variables and outputs of a module version, or of one of its submodules."""
    subs = body.get("submodules") or {}
    src = body
    if sub and sub not in subs and sub.startswith("modules/") and sub[8:] in subs:
        sub = sub[8:]  # a source address says //modules/x; the registry keys it as x
    if sub:
        if sub not in subs:
            raise RegistryError(f"no submodule '{sub}'; available: "
                                + (", ".join(sorted(subs)) or "none"), EXIT_NOT_FOUND)
        src = subs[sub]
    inputs = [{"name": k, "type": type_str(v.get("type")), "required": v.get("required"),
               "default": v.get("default"), "sensitive": v.get("sensitive"),
               "description": v.get("description")}
              for k, v in (src.get("variables") or {}).items()]
    outputs = [{"name": k, "sensitive": v.get("sensitive"), "description": v.get("description")}
               for k, v in (src.get("outputs") or {}).items()]
    providers = [{"name": p.get("name"), "source": p.get("full_name"),
                  "version_constraint": p.get("version_constraint")}
                 for p in src.get("providers") or []]
    return {"inputs": inputs, "outputs": outputs, "providers": providers, "submodule": sub,
            "submodules": sorted(subs), "schema_error": src.get("schema_error") or None}


# ---------- resource docs: markdown -> fields ----------
#
# Provider docs come in several house styles, measured against live docs on 2026-12-08:
#   * `name` - (Required) text                 aws, azurerm, vault, most hand-written docs
#   * `name` (Optional) - text                 google, digitalocean (flag before the dash)
#   - `name` - (Optional, Boolean) text        ibm (type inside the flag)
#   - `name`  (Optional, List) text            ibm (no separator at all)
#   * `a`, `b` - (Optional) text               newrelic (one bullet, several fields)
#   * `name` - (Optional) (Updatable) text     oci (several paren groups)
#   - `name` (String) text                     tfplugindocs "## Schema" (kubernetes, helm...)
# Nesting is shown by INDENTATION (oci tabs, ibm two spaces), by a sentence ("A `x` block
# supports"), by a heading ("### `x` Block", "### Nested `x` blocks", "### Nested Schema
# for `a.b`") or by a line "Nested schema for **x**:". Indentation is the most reliable of
# these, so a bullet's parent is the nearest earlier bullet that is less indented.

_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{2,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^(?P<indent>[ \t]*)[*+-]\s+(?P<names>`[^`]+`(?:\s*(?:,|and|or)\s*`[^`]+`)*)"
                   r"\s*(?:[-:–—]\s*)?(?P<parens>(?:\([^()]*(?:\([^()]*\)[^()]*)*\)\s*)*)"
                   r"(?:[-:–—]\s*)?(?P<desc>.*)$")
_PAREN = re.compile(r"\(([^()]*(?:\([^()]*\)[^()]*)*)\)")
_BLOCK_SENTENCE = re.compile(r"^\s*(?:<a [^>]*></a>)?\s*(?:All\s+(?:nested\s+)?)?(?:An?|The|Each|Nested)?\s*"
                             r"`([^`]+)`\s+(?:blocks?|objects?|configuration blocks?)\b", re.I)
_NESTED_SCHEMA = re.compile(r"^\s*(?:#{2,6}\s+)?Nested sche(?:ma|me) for\s+(?:`([^`]+)`|\*\*([^*]+)\*\*)",
                            re.I)
_SCHEMA_MODE = re.compile(r"^\s*(?:#{2,6}\s+)?(Required|Optional|Read-Only):?\s*$", re.I)
# What makes a line introduce a block's fields rather than merely mention one in prose.
_BLOCK_INTRO = re.compile(r"\b(?:supports?|contains?|exports?|accepts?|the following)\b|:\s*$", re.I)
_SEPARATED = re.compile(r"^\s*[*+-]\s+`[^`]+`\s*[-:–—]\s")
# HCL field names are lower snake_case; a quoted or ALL-CAPS name in a list is a value.
_ENUM_VALUE = re.compile(r"[\"'].*|[A-Z0-9_]+")
_FLAGGED = re.compile(r"\((?:[^)]*\b)?(Required|Optional)\b", re.I)


def _indent_width(ws: str) -> int:
    return len(ws.replace("\t", "    "))


def _section_kind(heading: str) -> str:
    """What an H2 section holds: arguments, attributes, schema, timeouts, skip or other."""
    h = heading.lower().strip()
    if re.match(r"arguments?\s+reference", h):
        return "arguments"
    if re.match(r"attributes?\s+reference", h):
        return "attributes"
    if h == "schema":
        return "schema"
    if h == "timeouts":
        return "timeouts"
    if re.match(r"(example|import|additional example|api provider)", h):
        return "skip"
    return "other"


def _heading_block(text: str) -> str | None:
    """A block named by an H3+ heading: exactly one backticked name, or Nested Schema."""
    nested = _NESTED_SCHEMA.match("### " + text)
    if nested:
        return (nested.group(1) or nested.group(2)).strip()
    names = re.findall(r"`([^`]+)`", text)
    return names[0].strip() if len(names) == 1 else None


def _flag_required(flags: list[str]) -> bool | None:
    tokens = [t.strip().lower() for f in flags for t in re.split(r"[,;]", f)]
    if "required" in tokens:
        return True
    if "optional" in tokens:
        return False
    return None


def parse_resource_doc(md: str) -> dict:
    """Pull argument and attribute fields out of a provider resource doc.

    Reports what the doc states and nothing else: a type only where the doc gives one
    (tfplugindocs style), Required/Optional only where a flag says so. Every field records
    the heading it sat under. `unparsed` lists lines that carry a Required/Optional flag
    but did not become a field, so a partial miss is visible instead of silent.
    """
    out = {"arguments": [], "attributes": []}
    raw = {"arguments": [], "attributes": []}
    unparsed: list = []
    kind = None          # current H2 section kind
    h2 = h3 = None       # heading texts
    head_block = None    # block named by a heading, sentence or "Nested schema for" line
    mode = None          # tfplugindocs: required / optional / read-only
    stack: list = []     # (indent, field) of open bullets, for indentation nesting
    cur = None           # field a continuation line belongs to
    in_fence = False

    def keep(text):
        if kind in ("arguments", "timeouts", "other"):
            raw["arguments"].append(text)
        elif kind == "attributes":
            raw["attributes"].append(text)
        elif kind == "schema":
            raw["arguments"].append(text)
            raw["attributes"].append(text)

    for lineno, line in enumerate(md.splitlines(), 1):
        if _FENCE.match(line):
            in_fence, cur = not in_fence, None
            keep(line)
            continue
        if in_fence:
            keep(line)
            continue
        hm = _HEADING.match(line)
        if hm:
            level, text = len(hm.group(1)), hm.group(2)
            stack, cur = [], None
            if level == 2:
                kind, h2, h3, head_block, mode = _section_kind(text), text, None, None, None
                if kind == "timeouts":
                    head_block = "timeouts"
                continue
            if kind == "skip" or kind is None:
                continue
            keep(line)
            sm = _SCHEMA_MODE.match(line)
            if sm and kind == "schema":
                mode, head_block = sm.group(1).lower(), None
                continue
            h3, head_block = text, _heading_block(text)
            if kind == "schema":
                mode = None
            continue
        if kind in (None, "skip"):
            continue
        keep(line)

        nested = _NESTED_SCHEMA.match(line)
        if nested:
            # Names the bullet just above it; indentation already carries that, so this
            # only matters when the nested list is not indented (tfplugindocs).
            if not line.startswith((" ", "\t")):
                head_block, stack = (nested.group(1) or nested.group(2)).strip(), []
            cur = None
            continue
        sm = _SCHEMA_MODE.match(line)
        if sm and kind == "schema":
            mode, cur = sm.group(1).lower(), None
            continue
        bs = _BLOCK_SENTENCE.match(line)
        if bs and not _ITEM.match(line) and _BLOCK_INTRO.search(line):
            head_block, stack, cur = bs.group(1).strip(), [], None
            continue

        item = _ITEM.match(line)
        if item:
            indent = _indent_width(item.group("indent"))
            while stack and stack[-1][0] >= indent:
                stack.pop()
            parents = [f["name"] for _, f in stack]
            block = ".".join([b for b in [head_block, *parents] if b]) or None
            flags = [p.strip() for p in _PAREN.findall(item.group("parens"))]
            names = [n.strip() for n in re.findall(r"`([^`]+)`", item.group("names"))]
            if all(_ENUM_VALUE.fullmatch(n) for n in names):
                continue  # an enum value listed under a field (google), not a field
            if kind == "schema":
                if not mode:
                    unparsed.append({"line": lineno, "text": line.strip()[:160]})
                    continue
                section = "attributes" if mode == "read-only" else "arguments"
                required = mode == "required"
                doc_type, flag_text = (flags[0] if flags else None), mode.capitalize()
            else:
                required = _flag_required(flags)
                if kind == "other" and required is None:
                    # Outside the reference sections an unflagged bullet is usually prose,
                    # an enum value or a permission name. One with a description may be a
                    # real field (vsphere does this), so it is reported, not returned.
                    desc = item.group("desc").strip()
                    if desc and (_SEPARATED.match(line) or desc[0].isupper()):
                        unparsed.append({"line": lineno, "text": line.strip()[:160]})
                    continue
                section = "attributes" if kind == "attributes" else "arguments"
                if section == "attributes" and required is not None:
                    section = "arguments"  # an argument documented under the attributes
                doc_type, flag_text = None, "; ".join(flags) or None
            field = None
            for name in names:
                field = {"name": name, "block": block, "required": required,
                         "computed": "computed" in (flag_text or "").lower()
                         or (kind == "schema" and mode == "read-only"),
                         "flags": flag_text, "doc_type": doc_type,
                         "heading": h3 or h2, "description": item.group("desc").strip()}
                out[section].append(field)
            stack.append((indent, field))
            cur = field
            continue

        if not line.strip():
            cur = None
            continue
        if _FLAGGED.search(line) and re.match(r"^\s*[*+-]\s", line):
            unparsed.append({"line": lineno, "text": line.strip()[:160]})
            continue
        if cur and line.startswith((" ", "\t")):
            cur["description"] = (cur["description"] + " " + line.strip()).strip()

    for a in out["attributes"]:
        a.pop("required", None)  # attributes are exported, not set; the flag means nothing
    out["raw"] = {k: "\n".join(v).strip() for k, v in raw.items()}
    out["unparsed"] = unparsed
    return out


def resource_doc_name(resource: str, provider: str) -> str:
    """aws_vpc + hashicorp/aws -> vpc. The docs API names a resource without its prefix."""
    pname = provider.split("/")[-1]
    # google-beta's resources are named google_*, so try the name before any '-' as well.
    for prefix in (pname.replace("-", "_") + "_", pname.split("-")[0] + "_"):
        if resource.startswith(prefix):
            return resource[len(prefix):]
    return resource


# ---------- output ----------

def emit(command: str, data, provenance, warnings: list, fmt: str) -> None:
    if fmt == "json":
        print(json.dumps({"ok": True, "command": command, "data": data,
                          "provenance": provenance, "warnings": warnings, "error": None},
                         indent=2))
    else:
        print(_render_text(command, data, provenance, warnings))


def fail(command: str, err: RegistryError, fmt: str) -> int:
    if fmt == "json":
        print(json.dumps({"ok": False, "command": command, "data": None, "provenance": None,
                          "warnings": [], "error": {"message": str(err), "code": err.code}},
                         indent=2))
    else:
        print(f"error: {err}", file=sys.stderr)
    return err.code


def _cache_warnings(prov: dict) -> list:
    if prov.get("cached") and prov.get("moving"):
        age = prov.get("age_hours")
        return [f"cache age {'unknown' if age is None else f'{age:.1f}h'} "
                f"(retrieved {prov.get('retrieved_at')}): a moving path (search or 'latest'), "
                "so the registry may have changed since; --refresh re-fetches"]
    return []


def _index_warnings(index: dict, address: str) -> list:
    # The API serves one index for hashicorp/x and opentofu/x, and its notice says "You are
    # using opentofu/x ..." either way (two phrasings seen: "instead of hashicorp/x", "which
    # is a mirror of hashicorp/x"). Asked for another address, that sentence is false about
    # this call, so it is dropped; any other notice is passed on.
    w = []
    for x in index.get("warnings") or []:
        if not isinstance(x, str):
            continue
        m = re.match(r"You are using ([\w.-]+/[\w.-]+)", x)
        if m and m.group(1).lower() != address.lower():
            continue  # "You are using opentofu/x ..." said to someone who asked for hashicorp/x
        w.append(f"registry notice: {x}")
    if index.get("is_blocked"):
        w.append("the registry marks this entry as blocked")
    fork = index.get("fork_of") or {}
    if fork.get("namespace"):
        w.append(f"fork of {fork['namespace']}/{fork.get('name')}")
    return w


def _render_text(command, data, provenance, warnings) -> str:
    lines = []
    if command == "search":
        lines.append(f"{len(data['results'])} result(s) for '{data['query']}'"
                     + (f" [type={data['type']}]" if data.get("type") else ""))
        for r in data["results"]:
            label = r["address"] if r["type"] in ("module", "provider") else r["title"]
            lines.append(f"  {r['type']:<20} {label or r['id']}  {r['version'] or ''}")
            if r.get("description"):
                lines.append(f"      {r['description']}")
    elif command == "versions":
        lines.append(f"{data['address']} ({data['kind']}): latest {data['latest']}, "
                     f"{len(data['versions'])} version(s)")
        lines.extend(f"  {v['id']}  {v.get('published', '')}" for v in data["versions"])
    elif command == "inspect-module":
        hdr = f"{data['address']}  {data['version']}"
        if data.get("submodule"):
            hdr += f"  //{data['submodule']}"
        lines.append(hdr)
        for i in data.get("inputs", []):
            req = "required" if i.get("required") else "optional"
            lines.append(f"  in  {i['name']}: {i.get('type')} [{req}]")
        lines.extend(f"  out {o['name']}" for o in data.get("outputs", []))
        lines.extend(f"  provider {p['name']} {p['source']} {p['version_constraint'] or ''}"
                     for p in data.get("providers", []))
        if data.get("versions"):
            lines.append("  versions: " + ", ".join(data["versions"][:20])
                         + (" ..." if len(data["versions"]) > 20 else ""))
        if data.get("submodules"):
            lines.append("  submodules: " + ", ".join(data["submodules"]))
    elif command == "inspect-resource":
        lines.append(f"{data['resource']} ({data['provider']} {data['version']}, "
                     f"{data['kind']})")
        for sec in ("arguments", "attributes"):
            for a in data.get(sec, []):
                where = f"{a['block']}." if a.get("block") else ""
                flag = f" ({a['flags']})" if a.get("flags") else ""
                lines.append(f"  {sec[:3]} {where}{a['name']}{flag}")
        for u in data.get("unparsed", []):
            lines.append(f"  unparsed line {u['line']}: {u['text']}")
        for sec, text in (data.get("raw") or {}).items():
            lines.append(f"--- raw {sec} ---\n{text}")
    if provenance:
        lines.append(f"  ({'cache' if provenance.get('cached') else 'live'}: "
                     f"{provenance.get('source_url')})")
    lines.extend(f"  warning: {w}" for w in warnings)
    return "\n".join(lines)


# ---------- commands ----------

def _fetcher(args) -> Fetcher:
    return Fetcher(Path(args.cache_dir), offline=args.offline, refresh=args.refresh,
                   max_age_h=args.max_age_hours)


def _done(command: str, f: Fetcher, data, prov, warnings: list, fmt: str) -> int:
    emit(command, data, prov, warnings + f.write_errors, fmt)
    return EXIT_OK


def cmd_search(args) -> int:
    f = _fetcher(args)
    try:
        if not args.query.strip():
            raise RegistryError("search needs a non-empty query", EXIT_USAGE)
        if not 1 <= args.limit <= SEARCH_CAP:
            raise RegistryError(f"--limit must be 1..{SEARCH_CAP} (the API returns at most "
                                f"{SEARCH_CAP})", EXIT_USAGE)
        body, prov = f.get(f"search?q={urllib.parse.quote(args.query)}", moving=True)
    except RegistryError as e:
        return fail("search", e, args.format)
    results = search_view(body if isinstance(body, list) else [], args.type, args.limit)
    warnings = _cache_warnings(prov)
    if args.type:
        warnings.append(f"--type filters the API's top {SEARCH_CAP} matches across all types; "
                        "a more specific query finds entries ranked lower")
    return _done("search", f, {"query": args.query, "type": args.type, "api_cap": SEARCH_CAP,
                               "results": results}, prov, warnings, args.format)


def _index_path(address: str) -> tuple[str, str, str]:
    parts = [x.lower() for x in address.strip("/").split("/")]
    check_names(*parts)
    if len(parts) == 2:
        return "provider", "/".join(parts), f"providers/{parts[0]}/{parts[1]}/index.json"
    if len(parts) == 3:
        return "module", "/".join(parts), f"modules/{parts[0]}/{parts[1]}/{parts[2]}/index.json"
    raise RegistryError("address must be 'namespace/name' (provider) or "
                        f"'namespace/name/target_system' (module), got '{address}'", EXIT_USAGE)


def _version_warnings(versions: list, chosen: str | None) -> list:
    if chosen and not has_stable(versions):
        return [f"no stable release is listed; resolved the highest prerelease, {chosen}"]
    return []


def cmd_versions(args) -> int:
    f = _fetcher(args)
    try:
        if args.limit < 0:
            raise RegistryError("--limit must be 0 (all) or more", EXIT_USAGE)
        kind, address, path = _index_path(args.address)
        body, prov = f.get(path, moving=True)
    except RegistryError as e:
        return fail("versions", e, args.format)
    versions = body.get("versions") or []
    latest = latest_version(versions)
    shown = versions[: args.limit] if args.limit else versions
    warnings = _cache_warnings(prov) + _index_warnings(body, address) + \
        _version_warnings(versions, latest)
    if len(shown) < len(versions):
        warnings.append(f"showing {len(shown)} of {len(versions)} versions; --limit 0 shows all")
    return _done("versions", f, {"address": address, "kind": kind, "latest": latest,
                                 "total": len(versions), "versions": shown},
                 prov, warnings, args.format)


MODULE_FIELDS = {"inputs", "outputs", "providers", "versions", "meta"}


def _check_fields(fields: str | None, allowed: set) -> set | None:
    if not fields:
        return None
    wanted = {x.strip() for x in fields.split(",") if x.strip()}
    bad = wanted - allowed
    if bad:
        raise RegistryError(f"unknown --fields {', '.join(sorted(bad))}; choose from "
                            f"{', '.join(sorted(allowed))}", EXIT_USAGE)
    return wanted


def cmd_inspect_module(args) -> int:
    f = _fetcher(args)
    warnings: list = []
    try:
        wanted = _check_fields(args.fields, MODULE_FIELDS)
        check_filter(args.filter)
        t = parse_module_target(args.target)
        address = f"{t['namespace']}/{t['name']}/{t['target_system']}"
        base = f"modules/{address}"
        version, all_versions = t["version"], None
        if not version or (wanted and "versions" in wanted):
            idx, iprov = f.get(f"{base}/index.json", moving=True)
            all_versions = idx.get("versions") or []
            warnings += _cache_warnings(iprov) + _index_warnings(idx, address)
            if not version:
                version = latest_version(all_versions)
                if not version:
                    raise RegistryError(f"no versions listed for {address}", EXIT_NOT_FOUND)
                check_names(version)  # came from the registry's response, not the caller
                warnings += _version_warnings(all_versions, version)
                warnings.append(f"no version given: resolved latest = {version}")
        try:
            body, prov = f.get(f"{base}/{version}/index.json", moving=False)
        except RegistryError as e:
            if e.code == EXIT_NOT_FOUND and t["version"]:
                raise RegistryError(f"{e}; check the version with: versions {address}",
                                    EXIT_NOT_FOUND) from e
            raise
        view = module_view(body, t["submodule"])
        inputs = _apply_filter(view["inputs"], args.filter)
        outputs = _apply_filter(view["outputs"], args.filter)
    except RegistryError as e:
        return fail("inspect-module", e, args.format)

    if view["schema_error"]:
        warnings.append(f"registry could not fully parse this module: {view['schema_error']}")
    full = {
        "address": address, "version": version, "submodule": view["submodule"],
        "source": body.get("link") or body.get("vcs_repository"),
        "licenses": [lic.get("spdx") for lic in body.get("licenses") or []
                     if isinstance(lic, dict)],
        "inputs": inputs, "outputs": outputs,
        "providers": view["providers"], "submodules": view["submodules"],
    }
    if all_versions is not None:
        full["versions"] = [v.get("id") for v in all_versions]
    if wanted:
        meta = {"address", "version", "submodule", "source", "licenses", "submodules"}
        data = {k: v for k, v in full.items()
                if k in wanted or (k in meta and "meta" in wanted) or k in ("address", "version")}
    else:
        data = full
    data["counts"] = {"inputs": len(inputs), "outputs": len(outputs)}
    return _done("inspect-module", f, data, prov, warnings, args.format)


def _block_matches(block: str | None, wanted: str) -> bool:
    """--block '' is top level; otherwise the full dotted path or its last segment."""
    if wanted == "":
        return not block
    return bool(block) and (block == wanted or block.split(".")[-1] == wanted)


def cmd_inspect_resource(args) -> int:
    f = _fetcher(args)
    kind = "datasources" if args.data_source else "resources"
    warnings: list = []
    try:
        if args.provider:
            provider = args.provider.strip("/").lower()
            if provider.count("/") != 1:
                raise RegistryError(f"--provider must be 'namespace/name', got {args.provider!r}"
                                    " (a module address has three parts)", EXIT_USAGE)
        else:
            provider = EXACT_PROVIDER.get(args.resource) or next(
                (p for pre, p in PREFIX_PROVIDER.items() if args.resource.startswith(pre)), None)
            if not provider:
                raise RegistryError(
                    f"cannot infer the provider for '{args.resource}'; pass --provider "
                    f"namespace/name (find it with: search {args.resource.split('_')[0]} "
                    "--type provider)", EXIT_USAGE)
        check_filter(args.filter)
        version = norm_version(args.version)
        check_names(args.resource, *provider.split("/"), *([version] if version else []))
        # The unversioned index carries the registry's notices (deprecation and the like),
        # so it is read even when a version is given. Its failure never fails the lookup.
        try:
            idx, iprov = f.get(f"providers/{provider}/index.json", moving=True)
        except RegistryError as e:
            if not version or e.code == EXIT_USAGE:
                raise
            idx, iprov = {}, {}
        warnings += _cache_warnings(iprov) + _index_warnings(idx, provider)
        if not version:
            version = latest_version(idx.get("versions") or [])
            if not version:
                raise RegistryError(f"no versions listed for {provider}", EXIT_NOT_FOUND)
            check_names(version)  # came from the registry's response, not the caller
            warnings += _version_warnings(idx.get("versions") or [], version)
        name = resource_doc_name(args.resource, provider)
        try:
            md, prov = f.get(f"providers/{provider}/{version}/{kind}/{name}.md",
                             moving=False, as_json=False)
        except RegistryError as e:
            if e.code != EXIT_NOT_FOUND:
                raise
            raise RegistryError(f"{e}{_suggest(f, provider, version, kind, name)}",
                                EXIT_NOT_FOUND) from e
        doc = parse_resource_doc(md)
        if args.block is not None:
            blocks = sorted({i["block"] for sec in ("arguments", "attributes")
                             for i in doc[sec] if i["block"]})
            if args.block and not any(_block_matches(b, args.block) for b in blocks):
                raise RegistryError(f"no block '{args.block}' in this doc; blocks: "
                                    + (", ".join(blocks) or "none"), EXIT_NOT_FOUND)
        data = {"resource": args.resource, "provider": provider, "version": version,
                "kind": "data source" if args.data_source else "resource"}
        sections = ("arguments", "attributes") if args.section == "all" else (args.section,)
        for sec in sections:
            items = doc[sec]
            if args.block is not None:
                items = [i for i in items if _block_matches(i["block"], args.block)]
            data[sec] = _apply_filter(items, args.filter)
    except RegistryError as e:
        return fail("inspect-resource", e, args.format)

    for sec in sections:
        if not doc[sec]:
            warnings.append(f"no {sec} recognised in this doc; returning the raw section "
                            "instead. Read it, do not guess the fields")
            data.setdefault("raw", {})[sec] = doc["raw"][sec] or "(section not found)"
    if doc["unparsed"]:
        data["unparsed"] = doc["unparsed"]
        warnings.append(f"{len(doc['unparsed'])} line(s) look like fields but were not parsed; "
                        "they are listed under 'unparsed'. The field list may be incomplete")
    if args.raw:
        data["raw"] = {sec: doc["raw"][sec] for sec in sections}
    return _done("inspect-resource", f, data, prov, warnings, args.format)


def _suggest(f: Fetcher, provider: str, version: str, kind: str, name: str) -> str:
    """On a 404, name the closest documented items so the caller does not have to guess."""
    try:
        idx, _ = f.get(f"providers/{provider}/{version}/index.json", moving=False)
    except RegistryError as e:
        return "; check the version with: versions " + provider if e.code == EXIT_NOT_FOUND else ""
    names = [d.get("name", "") for d in (idx.get("docs") or {}).get(kind) or []]
    close = [n for n in names if name in n or n in name]
    close += [n for n in difflib.get_close_matches(name, names, n=5, cutoff=0.6)
              if n not in close]
    return ("; documented names that are close: " + ", ".join(close[:8])) if close else ""


class _Parser(argparse.ArgumentParser):
    """argparse that answers in the JSON envelope when --format json was asked for."""

    def error(self, message):
        argv = sys.argv[1:]
        if any(a == "--format=json" for a in argv) or any(
                a == "--format" and argv[i + 1:i + 2] == ["json"] for i, a in enumerate(argv)):
            fail(self.prog.split()[-1], RegistryError(message, EXIT_USAGE), "json")
            sys.exit(EXIT_USAGE)
        super().error(message)


def _hours(text: str) -> float:
    v = float(text)
    if not math.isfinite(v) or v < 0:
        raise argparse.ArgumentTypeError("must be a finite number of hours, 0 or more")
    return v


def _global_options(p: argparse.ArgumentParser, *, top: bool) -> None:
    # Declared on the top parser AND on every subcommand, so a flag works on either side of
    # the subcommand. SUPPRESS on the subcommand keeps it from overwriting the top value.
    d = (lambda v: v) if top else (lambda v: argparse.SUPPRESS)
    p.add_argument("--cache-dir", default=d(str(DEFAULT_CACHE)), help="snapshot cache directory")
    p.add_argument("--offline", action="store_true", default=d(False),
                   help="use the cache only; never the network")
    p.add_argument("--refresh", action="store_true", default=d(False),
                   help="bypass the cache and re-fetch")
    p.add_argument("--max-age-hours", type=_hours, default=d(24.0),
                   help="TTL for moving paths (search, unversioned index); versions never expire")
    p.add_argument("--format", choices=["text", "json"], default=d("text"))


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="tofu_registry.py", description="OpenTofu Registry docs CLI")
    _global_options(p, top=True)
    sub = p.add_subparsers(dest="command", required=True, parser_class=_Parser)

    def cmd(name, **kw):
        sp = sub.add_parser(name, **kw)
        _global_options(sp, top=False)
        return sp

    s = cmd("search", help="search modules, providers, resources, data sources")
    s.add_argument("query")
    s.add_argument("--type", choices=sorted(SEARCH_TYPES))
    s.add_argument("--limit", type=int, default=SEARCH_CAP, help=f"1..{SEARCH_CAP}")
    s.set_defaults(func=cmd_search)

    v = cmd("versions", help="list versions of a module or provider")
    v.add_argument("address", help="namespace/name (provider) or namespace/name/target_system")
    v.add_argument("--limit", type=int, default=20, help="how many to list, newest first; 0 = all")
    v.set_defaults(func=cmd_versions)

    im = cmd("inspect-module", help="a module's inputs, outputs, providers")
    im.add_argument("target", help="namespace/name/target_system[/version][//submodule]")
    im.add_argument("--fields", help="comma list: " + ",".join(sorted(MODULE_FIELDS)))
    im.add_argument("--filter", help="keep inputs/outputs whose name matches, e.g. name~cidr")
    im.set_defaults(func=cmd_inspect_module)

    ir = cmd("inspect-resource", help="a resource's or data source's documented fields")
    ir.add_argument("resource", help="resource type, e.g. aws_vpc")
    ir.add_argument("--provider", help="namespace/name; inferred from common prefixes")
    ir.add_argument("--version", help="provider version; default latest stable")
    ir.add_argument("--data-source", action="store_true", help="the data source, not the resource")
    ir.add_argument("--section", choices=["arguments", "attributes", "all"], default="all")
    ir.add_argument("--block", help="only this nested block: full path or last segment; "
                                    "'' = top level")
    ir.add_argument("--filter", help="keep fields whose name matches, e.g. name~cidr")
    ir.add_argument("--raw", action="store_true", help="also return the section's markdown")
    ir.set_defaults(func=cmd_inspect_resource)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.offline and args.refresh:
        return fail(args.command, RegistryError("--offline and --refresh contradict each "
                                                "other; pass one", EXIT_USAGE), args.format)
    try:
        return args.func(args)
    except RegistryError as e:
        return fail(args.command, e, args.format)
    except OSError as e:  # anything local the commands did not anticipate: still an envelope
        return fail(args.command, RegistryError(f"local I/O error: {e}", EXIT_NET), args.format)


if __name__ == "__main__":
    sys.exit(main())
