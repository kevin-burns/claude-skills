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
import hashlib
import http.client
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

API_HOST = "api.opentofu.org"
API_ROOT = "/registry/docs"
DEFAULT_CACHE = Path.home() / ".cache" / "tofu-registry"
EXIT_OK, EXIT_NOT_FOUND, EXIT_USAGE, EXIT_NET = 0, 1, 2, 3
SEARCH_CAP = 10  # the API returns at most 10 results and ignores any limit parameter

# Resource-type prefix -> provider address. A convenience, not a registry: anything not
# listed needs --provider. All of these live under hashicorp/ in the OpenTofu Registry.
PREFIX_PROVIDER = {
    "aws_": "hashicorp/aws", "azurerm_": "hashicorp/azurerm", "azuread_": "hashicorp/azuread",
    "google_": "hashicorp/google", "kubernetes_": "hashicorp/kubernetes",
    "helm_": "hashicorp/helm", "random_": "hashicorp/random", "null_": "hashicorp/null",
    "tls_": "hashicorp/tls", "local_": "hashicorp/local",
}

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


class Fetcher:
    """Fetch API paths through an on-disk snapshot cache.

    A versioned path is immutable and never expires. A moving path (search, an unversioned
    index) carries a TTL; past it the payload is re-fetched, except under --offline, which
    serves it and reports its age.
    """

    def __init__(self, cache_dir: Path, *, offline: bool, refresh: bool, max_age_h: float):
        self.cache_dir, self.offline, self.refresh, self.max_age_h = (
            cache_dir, offline, refresh, max_age_h)

    def get(self, path: str, *, moving: bool, as_json: bool = True):
        """Return (body, provenance). path is relative to /registry/docs, query included."""
        url = f"https://{API_HOST}{API_ROOT}/{path.lstrip('/')}"
        cache_file = self.cache_dir / (_cache_key(path) + ".json")
        ttl = self.max_age_h if moving else None

        stale = None
        if cache_file.exists() and not self.refresh:
            env = json.loads(cache_file.read_text(encoding="utf-8"))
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
            raise RegistryError(f"offline: no cached payload for {url}", EXIT_NOT_FOUND)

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
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps({"source_url": url, "retrieved_at": retrieved,
                                          "body": body}), encoding="utf-8")
        return body, {"source_url": url, "source_kind": "opentofu_registry_docs_api",
                      "retrieved_at": retrieved, "cached": False, "age_hours": 0.0,
                      "moving": moving}

    @staticmethod
    def _http_get(path: str, url: str, stale: dict | None) -> tuple[int, str]:
        # http.client rather than urllib: it can only speak HTTPS to the one host, so a
        # file:// or redirected scheme is structurally impossible (bandit B310).
        conn = http.client.HTTPSConnection(API_HOST, timeout=20)
        try:
            conn.request("GET", path, headers={"Accept": "application/json, text/markdown",
                                               "User-Agent": "tofu-registry-cli"})
            resp = conn.getresponse()
            return resp.status, resp.read().decode("utf-8", errors="replace")
        except (OSError, http.client.HTTPException) as e:
            hint = (f"; a cached copy from {stale.get('retrieved_at')} is past its TTL, "
                    "pass --offline to use it anyway" if stale else "")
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


def latest_version(versions: list[dict]) -> str | None:
    """Highest stable version by semver. The API lists newest-first today, but a backport
    patch published after a newer major would sit first, so order is not trusted."""
    ids = [v.get("id", "") for v in versions]
    stable = [i for i in ids if (k := _semver_key(i)) and k[3]]
    pool = stable or [i for i in ids if _semver_key(i)]
    return max(pool, key=_semver_key) if pool else None


def norm_version(v: str) -> str:
    return v if v.startswith("v") else f"v{v}"


def type_str(t) -> str | None:
    """A module variable's type as the API gives it (cty's JSON form) -> HCL spelling.
    "string" -> string; ["list","string"] -> list(string); ["object",{...}] -> object({...})."""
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
    out = []
    for r in results:
        if wanted and r.get("type") != wanted:
            continue
        out.append({"type": r.get("type"), "address": r.get("addr"),
                    "id": r.get("id"), "version": r.get("version"),
                    "title": r.get("title"), "description": r.get("description")})
    return out[:limit]


def parse_module_target(target: str) -> dict:
    """'namespace/name/target_system[/version][//submodule]' -> parts."""
    mod, _, sub = target.strip("/").partition("//")
    parts = mod.strip("/").split("/")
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


def _apply_filter(items: list, flt: str | None) -> list:
    if not flt:
        return items
    m = re.match(r"\s*name\s*~\s*(.+)$", flt)
    needle = (m.group(1) if m else flt).strip().lower()
    return [i for i in items if needle in (i.get("name") or "").lower()]


def module_view(body: dict, sub: str | None) -> dict:
    """Variables and outputs of a module version, or of one of its submodules."""
    subs = body.get("submodules") or {}
    src = body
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
    return {"inputs": inputs, "outputs": outputs, "providers": providers,
            "submodules": sorted(subs), "schema_error": src.get("schema_error") or None}


# A bullet: "* `name` - (Required) text" / "- `name` - (Optional, Default: x) text".
_BULLET = re.compile(r"^\s*[*-]\s+`([^`]+)`\s*[-:–]\s*(?:\(([^)]*)\))?\s*(.*)$")
# What opens a nested block's argument list, in the three house styles seen so far:
#   "A `cors_rule` block supports the following:"            (azurerm, aws)
#   "<a name="nested_autoclass"></a>The `autoclass` block supports:"   (google)
#   "### `network_firewall_association` Block"               (aws headings)
_BLOCK_LINE = re.compile(r"^(?:<a [^>]*></a>)?\s*(?:An?|The|Each)\s+`([^`]+)`\s+"
                         r"(?:block|object|configuration block)\b", re.I)
_BLOCK_HEAD = re.compile(r"^#{3,6}\s+`?([A-Za-z0-9_]+)`?\s+(?:Configuration\s+)?Blocks?\s*$", re.I)
_SECTION = re.compile(r"^##\s+(.*?)\s*$")
# tfplugindocs style (kubernetes and most newer providers): "## Schema", then
# "### Required" / "### Optional" / "### Read-Only", "### Nested Schema for `a.b`" with
# "Required:" style labels, and bullets that state a type: "- `name` (String) text".
_SCHEMA_BULLET = re.compile(r"^\s*[*-]\s+`([^`]+)`\s+\(([^)]*)\)\s*(.*)$")
_SCHEMA_MODE = re.compile(r"^(?:###\s+)?(Required|Optional|Read-Only):?\s*$", re.I)
_SCHEMA_NESTED = re.compile(r"^###\s+Nested Schema for\s+`([^`]+)`", re.I)


def _section_kind(heading: str) -> str | None:
    h = heading.lower()
    if h == "schema":
        return "schema"
    if re.match(r"arguments?\s+reference", h):
        return "arguments"
    if re.match(r"attributes?\s+reference", h):
        return "attributes"
    return None


def parse_resource_doc(md: str) -> dict:
    """Pull argument and attribute bullets out of a provider resource doc.

    Reports what the doc states and nothing else: no types (the docs do not give them),
    Required/Optional only when the parenthesised flag says so. A bullet's description may
    wrap onto indented continuation lines; those are joined.
    """
    out = {"arguments": [], "attributes": []}
    raw = {"arguments": [], "attributes": []}
    kind, block, cur, in_fence, mode = None, None, None, False, None

    def keep(text):
        for k in (("arguments", "attributes") if kind == "schema" else (kind,)):
            raw[k].append(text)
    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            cur = None
            if kind:
                keep(line)
            continue
        if in_fence:
            if kind:
                keep(line)
            continue
        sec = _SECTION.match(line)
        if sec:
            kind, block, cur, mode = _section_kind(sec.group(1)), None, None, None
            continue
        if not kind:
            continue
        keep(line)
        if kind == "schema":
            cur, mode, block = _schema_line(line, out, cur, mode, block)
            continue
        head = _BLOCK_HEAD.match(line)
        if head:
            block, cur = head.group(1), None
            continue
        if line.startswith("#"):
            cur = None
            continue
        bl = _BLOCK_LINE.match(line)
        if bl:
            block, cur = bl.group(1), None
            continue
        b = _BULLET.match(line)
        if b and not line.startswith((" " * 4, "\t")):
            flags = (b.group(2) or "").strip()
            fl = flags.lower()
            required = True if fl.startswith("required") else (
                False if fl.startswith("optional") else None)
            cur = {"name": b.group(1), "block": block, "required": required,
                   "computed": "computed" in fl, "flags": flags or None, "doc_type": None,
                   "description": b.group(3).strip()}
            out[kind].append(cur)
            continue
        if cur and line.strip() and line.startswith((" ", "\t")):
            cur["description"] = (cur["description"] + " " + line.strip()).strip()
        elif not line.strip():
            cur = None
    for k in out:
        if k == "attributes":
            for a in out[k]:
                a.pop("required")  # attributes are exported, not set; the flag means nothing
    out["raw"] = {k: "\n".join(v).strip() for k, v in raw.items()}
    return out


def _schema_line(line, out, cur, mode, block):
    """One line of a tfplugindocs '## Schema' section. Returns (cur, mode, block)."""
    nested = _SCHEMA_NESTED.match(line)
    if nested:
        return None, None, nested.group(1)
    m = _SCHEMA_MODE.match(line.strip())
    if m and (line.startswith("###") or not line.startswith("#")):
        new_mode = m.group(1).lower()
        return None, new_mode, (None if line.startswith("###") else block)
    b = _SCHEMA_BULLET.match(line)
    if b and mode and not line.startswith((" " * 4, "\t")):
        item = {"name": b.group(1), "block": block, "required": mode == "required",
                "computed": mode == "read-only", "flags": mode.capitalize(),
                "doc_type": b.group(2).strip(), "description": b.group(3).strip()}
        (out["attributes"] if mode == "read-only" else out["arguments"]).append(item)
        return item, mode, block
    if cur and line.strip() and line.startswith((" ", "\t")):
        cur["description"] = (cur["description"] + " " + line.strip()).strip()
        return cur, mode, block
    return (None if not line.strip() else cur), mode, block


def resource_doc_name(resource: str, provider: str) -> str:
    """aws_vpc + hashicorp/aws -> vpc. The docs API names a resource without its prefix."""
    prefix = provider.split("/")[-1] + "_"
    return resource[len(prefix):] if resource.startswith(prefix) else resource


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
    # The API serves one index for hashicorp/x and opentofu/x, and its notice reads "You are
    # using opentofu/x instead of hashicorp/x" either way. Asked for hashicorp/x, that
    # sentence is false about this call, so it is dropped; any other notice is passed on.
    w = [f"registry notice: {x}" for x in index.get("warnings") or []
         if isinstance(x, str) and f"instead of {address}." not in x]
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


def cmd_search(args) -> int:
    from urllib.parse import quote
    try:
        body, prov = _fetcher(args).get(f"search?q={quote(args.query)}", moving=True)
    except RegistryError as e:
        return fail("search", e, args.format)
    results = search_view(body if isinstance(body, list) else [], args.type, args.limit)
    warnings = _cache_warnings(prov)
    if args.type and not results:
        warnings.append(f"the API returns only its top {SEARCH_CAP} matches across all types, "
                        f"and none were of type '{args.type}'; try a more specific query")
    emit("search", {"query": args.query, "type": args.type, "api_cap": SEARCH_CAP,
                    "results": results},
         prov, warnings, args.format)
    return EXIT_OK


def _index_path(address: str) -> tuple[str, str]:
    parts = address.strip("/").split("/")
    check_names(*parts)
    if len(parts) == 2 and all(parts):
        return "provider", f"providers/{parts[0]}/{parts[1]}/index.json"
    if len(parts) == 3 and all(parts):
        return "module", f"modules/{parts[0]}/{parts[1]}/{parts[2]}/index.json"
    raise RegistryError("address must be 'namespace/name' (provider) or "
                        f"'namespace/name/target_system' (module), got '{address}'", EXIT_USAGE)


def cmd_versions(args) -> int:
    try:
        kind, path = _index_path(args.address)
        body, prov = _fetcher(args).get(path, moving=True)
    except RegistryError as e:
        return fail("versions", e, args.format)
    versions = body.get("versions") or []
    emit("versions", {"address": args.address, "kind": kind,
                      "latest": latest_version(versions),
                      "versions": versions[: args.limit] if args.limit else versions},
         prov, _cache_warnings(prov) + _index_warnings(body, args.address), args.format)
    return EXIT_OK


def cmd_inspect_module(args) -> int:
    f = _fetcher(args)
    warnings: list = []
    try:
        t = parse_module_target(args.target)
        base = f"modules/{t['namespace']}/{t['name']}/{t['target_system']}"
        version, all_versions = t["version"], None
        if not version:
            idx, iprov = f.get(f"{base}/index.json", moving=True)
            all_versions = idx.get("versions") or []
            version = latest_version(all_versions)
            if not version:
                raise RegistryError(f"no versions listed for {base}", EXIT_NOT_FOUND)
            check_names(version)  # came from the registry's response, not the caller
            warnings += _cache_warnings(iprov) + _index_warnings(idx, base[len("modules/"):])
            warnings.append(f"no version given: resolved latest stable = {version}")
        body, prov = f.get(f"{base}/{version}/index.json", moving=False)
        view = module_view(body, t["submodule"])
    except RegistryError as e:
        return fail("inspect-module", e, args.format)

    if view["schema_error"]:
        warnings.append(f"registry could not fully parse this module: {view['schema_error']}")
    full = {
        "address": f"{t['namespace']}/{t['name']}/{t['target_system']}",
        "version": version, "submodule": t["submodule"],
        "source": body.get("link") or body.get("vcs_repository"),
        "licenses": [lic.get("spdx") for lic in body.get("licenses") or []
                     if isinstance(lic, dict)],
        "inputs": _apply_filter(view["inputs"], args.filter),
        "outputs": _apply_filter(view["outputs"], args.filter),
        "providers": view["providers"], "submodules": view["submodules"],
    }
    if all_versions is not None:
        full["versions"] = [v.get("id") for v in all_versions]
    if args.fields:
        wanted = {x.strip() for x in args.fields.split(",")}
        meta = {"address", "version", "submodule", "source", "licenses", "submodules"}
        data = {k: v for k, v in full.items()
                if k in wanted or (k in meta and "meta" in wanted)
                or k in ("address", "version")}
    else:
        data = full
    data["counts"] = {"inputs": len(full["inputs"]), "outputs": len(full["outputs"])}
    emit("inspect-module", data, prov, warnings, args.format)
    return EXIT_OK


def cmd_inspect_resource(args) -> int:
    provider = args.provider or next(
        (p for pre, p in PREFIX_PROVIDER.items() if args.resource.startswith(pre)), None)
    if not provider or provider.count("/") != 1:
        return fail("inspect-resource", RegistryError(
            f"cannot infer the provider for '{args.resource}'; pass --provider namespace/name",
            EXIT_USAGE), args.format)
    f = _fetcher(args)
    kind = "datasources" if args.data_source else "resources"
    warnings: list = []
    try:
        check_names(args.resource, *provider.split("/"), *([args.version] if args.version else []))
        version = norm_version(args.version) if args.version else None
        if not version:
            idx, iprov = f.get(f"providers/{provider}/index.json", moving=True)
            version = latest_version(idx.get("versions") or [])
            if not version:
                raise RegistryError(f"no versions listed for {provider}", EXIT_NOT_FOUND)
            check_names(version)  # came from the registry's response, not the caller
            warnings += _cache_warnings(iprov) + _index_warnings(idx, provider)
        name = resource_doc_name(args.resource, provider)
        try:
            md, prov = f.get(f"providers/{provider}/{version}/{kind}/{name}.md",
                             moving=False, as_json=False)
        except RegistryError as e:
            if e.code != EXIT_NOT_FOUND:
                raise
            raise RegistryError(f"{e}{_suggest(f, provider, version, kind, name)}",
                                EXIT_NOT_FOUND) from e
    except RegistryError as e:
        return fail("inspect-resource", e, args.format)

    doc = parse_resource_doc(md)
    data = {"resource": args.resource, "provider": provider, "version": version,
            "kind": "data source" if args.data_source else "resource"}
    sections = ("arguments", "attributes") if args.section == "all" else (args.section,)
    for sec in sections:
        items = doc[sec]
        if args.block is not None:
            items = [i for i in items if (i["block"] or "") == args.block]
        data[sec] = _apply_filter(items, args.filter)
        if not doc[sec]:
            warnings.append(f"no {sec} bullets recognised in this doc; returning the raw "
                            "section instead. Read it, do not guess the fields")
            data.setdefault("raw", {})[sec] = doc["raw"][sec] or "(section not found)"
    if args.raw:
        data["raw"] = {sec: doc["raw"][sec] for sec in sections}
    emit("inspect-resource", data, prov, warnings, args.format)
    return EXIT_OK


def _suggest(f: Fetcher, provider: str, version: str, kind: str, name: str) -> str:
    """On a 404, name the closest documented items so the caller does not have to guess."""
    try:
        idx, _ = f.get(f"providers/{provider}/{version}/index.json", moving=False)
    except RegistryError:
        return ""
    names = [d.get("name", "") for d in (idx.get("docs") or {}).get(kind) or []]
    stem = name.split("_")[0]
    close = [n for n in names if name in n or n in name] or [n for n in names
                                                             if n.startswith(stem)]
    return ("; documented names that are close: " + ", ".join(sorted(close)[:8])) if close else ""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="OpenTofu Registry docs CLI")
    p.add_argument("--cache-dir", default=str(DEFAULT_CACHE), help="snapshot cache directory")
    p.add_argument("--offline", action="store_true", help="use the cache only; never the network")
    p.add_argument("--refresh", action="store_true", help="bypass the cache and re-fetch")
    p.add_argument("--max-age-hours", type=float, default=24.0,
                   help="TTL for moving paths (search, unversioned index); versions never expire")
    p.add_argument("--format", choices=["text", "json"], default="text")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("search", help="search modules, providers, resources, data sources")
    s.add_argument("query")
    s.add_argument("--type", choices=sorted(SEARCH_TYPES))
    s.add_argument("--limit", type=int, default=SEARCH_CAP)
    s.set_defaults(func=cmd_search)

    v = sub.add_parser("versions", help="list versions of a module or provider")
    v.add_argument("address", help="namespace/name (provider) or namespace/name/target_system")
    v.add_argument("--limit", type=int, default=20, help="0 = all")
    v.set_defaults(func=cmd_versions)

    im = sub.add_parser("inspect-module", help="a module's inputs, outputs, providers")
    im.add_argument("target", help="namespace/name/target_system[/version][//submodule]")
    im.add_argument("--fields", help="comma list: inputs,outputs,providers,versions,meta")
    im.add_argument("--filter", help="keep inputs/outputs whose name matches, e.g. name~cidr")
    im.set_defaults(func=cmd_inspect_module)

    ir = sub.add_parser("inspect-resource", help="a resource's or data source's documented fields")
    ir.add_argument("resource", help="resource type, e.g. aws_vpc")
    ir.add_argument("--provider", help="namespace/name; inferred from common prefixes")
    ir.add_argument("--version", help="provider version; default latest stable")
    ir.add_argument("--data-source", action="store_true", help="the data source, not the resource")
    ir.add_argument("--section", choices=["arguments", "attributes", "all"], default="all")
    ir.add_argument("--block", help="only fields of this nested block ('' = top level)")
    ir.add_argument("--filter", help="keep fields whose name matches, e.g. name~cidr")
    ir.add_argument("--raw", action="store_true", help="also return the section's markdown")
    ir.set_defaults(func=cmd_inspect_resource)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
