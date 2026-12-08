#!/usr/bin/env python3
"""terraform-registry — provider-agnostic CLI over the Terraform Registry API.

Targeted search/inspect against the Registry's JSON API (any provider: aws, google,
azurerm, gitlab, openstack, ...) — fetch the payload, strip it locally, return only
what was asked for. No web-page scraping, no full-text crawl.

Two data planes:
  * Modules        -> Registry v1 JSON API (search, inputs/outputs/versions).
  * Resource schema -> NOT in the registry API; comes from a cached
                       `terraform providers schema -json` dump (see `refresh-schema`).

Every command emits a JSON envelope with provenance and caches payloads on disk so
repeat calls are offline and token-free (the source-snapshot pattern).

Examples:
  registry_helper.py search vpc --provider aws --limit 5
  registry_helper.py inspect-module terraform-aws-modules/vpc/aws --fields inputs --filter name~cidr
  registry_helper.py inspect-module Azure/avm-res-keyvault-vault/azurerm
  registry_helper.py refresh-schema --provider hetznercloud/hcloud
  registry_helper.py inspect-resource hcloud_server --block public_net

Exit codes: 0 ok | 1 not-found | 2 usage | 3 network/registry/local error.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_HOST = "registry.terraform.io"
DEFAULT_CACHE = Path.home() / ".cache" / "terraform-registry"
EXIT_OK, EXIT_NOT_FOUND, EXIT_USAGE, EXIT_NET = 0, 1, 2, 3

# Resource-type prefix -> registry provider name, for providers whose name is not the
# prefix itself. Any other prefix is tried as the provider name against the schema cache
# (hcloud_server -> hcloud), so a cached provider never needs --provider.
PREFIX_PROVIDER = {
    "aws_": "aws", "google_": "google", "azurerm_": "azurerm",
    "azuread_": "azuread", "gitlab_": "gitlab", "openstack_": "openstack",
    "kubernetes_": "kubernetes", "helm_": "helm",
}
MODULE_FIELDS = {"inputs", "outputs", "versions", "meta"}
_SEMVER = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


class RegistryError(Exception):
    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code


def _now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cache_key(path: str, params: dict, host: str = DEFAULT_HOST) -> str:
    """File name for a payload. A non-default host gets its own prefix, so a private
    registry is never answered from the public registry's entry for the same path; the
    default host keeps the bare name, so existing caches and fixtures stay valid.

    Query parameters also get a hash of their exact text: the readable slug alone
    folded 'vpc network', 'vpc-network' and 'vpc/network' into one file, and a
    case-insensitive filesystem folded 'VPC' into 'vpc'."""
    slug = re.sub(r"[^A-Za-z0-9._-]", "-", path.strip("/").replace("/", "_"))
    if host != DEFAULT_HOST:
        slug = re.sub(r"[^A-Za-z0-9._-]", "-", host) + "__" + slug
    if params:
        q = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        digest = hashlib.sha256(q.encode()).hexdigest()[:12]
        slug += "__" + re.sub(r"[^A-Za-z0-9._=&-]", "-", q)[:100] + "." + digest
    return slug + ".json"


def _age_hours(retrieved_at) -> float | None:
    if not isinstance(retrieved_at, str):
        return None
    try:
        then = dt.datetime.strptime(retrieved_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
    except ValueError:
        return None
    age = (dt.datetime.now(dt.UTC) - then).total_seconds() / 3600
    return age if age >= 0 else None  # a timestamp in the future is not trusted as fresh


def _read_json(path: Path):
    """A cache file's contents, or None when it is missing or not valid JSON."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_atomic(path: Path, payload) -> str | None:
    """Write JSON so a concurrent reader never sees half a file. Returns an error
    message instead of raising: a cache that cannot be written must not lose the answer."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp, path)
        except OSError:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError as e:
        return f"could not write the cache ({e}); the answer is live but will not be available offline"
    return None


def api_get(path: str, params: dict, *, host: str, cache_dir: Path, offline: bool,
            refresh: bool, max_age_h: float | None = None) -> tuple[dict, dict, list]:
    """Return (body, provenance, warnings). Reads/writes an on-disk snapshot cache.

    max_age_h=None marks an immutable path (a pinned module version): its cache never
    expires. A moving path (search, unversioned module = "latest") passes a TTL; past it
    the payload is re-fetched, except --offline, which serves it and reports its age.
    A cache entry that is not a JSON object with a dict body is ignored.
    """
    cache_file = cache_dir / _cache_key(path, params, host)
    url = f"https://{host}/{path.lstrip('/')}"
    if params:
        url += "?" + urllib.parse.urlencode(params)

    stale_env = None
    env = None if refresh else _read_json(cache_file)
    if not (isinstance(env, dict) and isinstance(env.get("body"), dict)):
        env = None
    if env is not None:
        age = _age_hours(env.get("retrieved_at"))
        expired = max_age_h is not None and (age is None or age > max_age_h)
        if not expired or offline:
            prov = {"source_url": url, "source_kind": "registry_module_api",
                    "retrieved_at": env.get("retrieved_at"), "cached": True,
                    "age_hours": None if age is None else round(age, 1),
                    "moving": max_age_h is not None}
            return env["body"], prov, []
        stale_env = env

    if offline:
        raise RegistryError(f"offline: no cached payload for {url} ({cache_file.name})",
                            EXIT_NOT_FOUND)

    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "User-Agent": "terraform-registry-cli"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raise RegistryError(f"registry returned HTTP {e.code} for {url}",
                            EXIT_NOT_FOUND if e.code == 404 else EXIT_NET) from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        hint = (f"; a cached copy from {stale_env.get('retrieved_at')} is past its TTL, "
                "pass --offline to use it anyway" if stale_env else "")
        raise RegistryError(f"failed to fetch {url}: {e}{hint}", EXIT_NET) from e
    if not isinstance(body, dict):
        raise RegistryError(f"registry returned a {type(body).__name__} for {url}, "
                            "expected a JSON object", EXIT_NET)

    retrieved = _now()
    err = _write_atomic(cache_file, {"source_url": url, "retrieved_at": retrieved,
                                     "body": body})
    return body, {"source_url": url, "source_kind": "registry_module_api",
                  "retrieved_at": retrieved, "cached": False, "age_hours": 0.0,
                  "moving": max_age_h is not None}, [err] if err else []


def _cache_warnings(prov: dict) -> list:
    """A moving path served from cache says how old it is: 'latest' may have moved on."""
    if prov.get("cached") and prov.get("moving"):
        age = prov.get("age_hours")
        return [f"cache age {'unknown' if age is None else f'{age:.1f}h'} "
                f"(retrieved {prov.get('retrieved_at')}): this is a moving path ('latest' or "
                "search), so the registry may have changed since; --refresh re-fetches"]
    return []


def emit(command: str, data, provenance: dict | None, warnings: list, fmt: str) -> None:
    if fmt == "json":
        print(json.dumps({"ok": True, "command": command, "data": data,
                          "provenance": provenance, "warnings": warnings, "error": None},
                         indent=2))
    else:
        print(_render_text(command, data, provenance, warnings))


def fail(command: str, err: RegistryError, fmt: str) -> int:
    if fmt == "json":
        print(json.dumps({"ok": False, "command": command, "data": None,
                          "provenance": None, "warnings": [],
                          "error": {"message": str(err), "code": err.code}}, indent=2))
    else:
        print(f"error: {err}", file=sys.stderr)
    return err.code


# ---------- validation ----------

def _check_filter(flt: str | None) -> None:
    """--filter is a substring of the name, written `name~text` or bare `text`."""
    if flt is None:
        return
    m = re.fullmatch(r"\s*name\s*~\s*(.*)", flt)
    needle = m.group(1) if m else flt
    if not needle.strip():
        raise RegistryError("--filter needs text to match, e.g. name~cidr", EXIT_USAGE)
    if not m and re.search(r"[~=<>]", flt):
        raise RegistryError(f"--filter supports only 'name~<text>' or a bare substring, "
                            f"got {flt!r}", EXIT_USAGE)


def _apply_filter(items: list, flt: str | None) -> list:
    if not flt:
        return items
    m = re.fullmatch(r"\s*name\s*~\s*(.+)", flt)
    needle = (m.group(1) if m else flt).strip().lower()
    return [i for i in items if needle in (i.get("name", "") or "").lower()]


def _check_names(*parts: str) -> None:
    for p in parts:
        if not _NAME.fullmatch(p or ""):
            raise RegistryError(f"not a valid registry name: {p!r}", EXIT_USAGE)


# ---------- commands ----------

def cmd_search(args) -> int:
    try:
        if not args.query.strip():
            raise RegistryError("search needs a query", EXIT_USAGE)
        if not 1 <= args.limit <= 100:
            raise RegistryError(f"--limit must be 1..100 (the registry's maximum), "
                                f"got {args.limit}", EXIT_USAGE)
        params = {"q": args.query, "limit": str(args.limit)}
        if args.provider:
            params["provider"] = args.provider
        if args.namespace:
            params["namespace"] = args.namespace
        body, prov, warnings = api_get("v1/modules/search", params, host=args.host,
                                       cache_dir=Path(args.cache_dir), offline=args.offline,
                                       refresh=args.refresh, max_age_h=args.max_age_hours)
    except RegistryError as e:
        return fail("search", e, args.format)
    mods = [{
        "id": m.get("id"), "namespace": m.get("namespace"), "name": m.get("name"),
        "provider": m.get("provider"), "version": m.get("version"),
        "description": m.get("description"), "downloads": m.get("downloads"),
        "verified": m.get("verified"), "source": m.get("source"),
    } for m in body.get("modules", []) or [] if isinstance(m, dict)]
    warnings = _cache_warnings(prov) + warnings
    if not mods and args.provider and "/" not in args.provider:
        warnings.append(f"no modules for provider '{args.provider}'. --provider is the "
                        "provider name (aws, hcloud), not its namespace (hetznercloud)")
    emit("search", {"query": args.query, "provider": args.provider,
                    "count": len(mods), "modules": mods}, prov, warnings, args.format)
    return EXIT_OK


def _resolve_module(target: str) -> tuple[str, dict]:
    """Accept 'ns/name/provider[/version][//sub/dir]' (Terraform's own // submodule syntax).

    Returns (api path, info). info["submodule"] is the path after //, if any; a version of
    'latest' is dropped (the registry 404s on .../latest) and noted in info["latest"].
    """
    mod, _, sub = target.strip("/").partition("//")
    parts = mod.strip("/").split("/")
    info_extra = {"submodule": sub.strip("/") or None, "latest": False}
    if len(parts) == 4 and parts[3].lower() == "latest":
        parts, info_extra["latest"] = parts[:3], True
    if len(parts) in (3, 4):
        _check_names(*parts[:3])
    if len(parts) == 3:
        ns, name, provider = parts
        return (f"v1/modules/{ns}/{name}/{provider}",
                {"namespace": ns, "name": name, "provider": provider, **info_extra})
    if len(parts) == 4:
        ns, name, provider, ver = parts
        if not _SEMVER.fullmatch(ver):
            hint = " (drop the leading 'v')" if _SEMVER.fullmatch(ver.lstrip("vV")) else ""
            raise RegistryError(f"not a version: {ver!r}; want MAJOR.MINOR.PATCH{hint}",
                                EXIT_USAGE)
        return (f"v1/modules/{ns}/{name}/{provider}/{ver}",
                {"namespace": ns, "name": name, "provider": provider, "version": ver, **info_extra})
    raise RegistryError(
        f"module target must be 'namespace/name/provider[/version][//modules/x]', got '{target}'",
        EXIT_USAGE)


def cmd_inspect_module(args) -> int:
    try:
        _check_filter(args.filter)
        wanted = None
        if args.fields is not None:
            wanted = {f.strip() for f in args.fields.split(",") if f.strip()}
            bad = wanted - MODULE_FIELDS
            if bad or not wanted:
                raise RegistryError(f"--fields takes {', '.join(sorted(MODULE_FIELDS))}; "
                                    f"got {args.fields!r}", EXIT_USAGE)
        path, info = _resolve_module(args.target)
        body, prov, warnings = api_get(path, {}, host=args.host,
                                       cache_dir=Path(args.cache_dir), offline=args.offline,
                                       refresh=args.refresh,
                                       max_age_h=None if info.get("version") else args.max_age_hours)
    except RegistryError as e:
        return fail("inspect-module", e, args.format)

    warnings = _cache_warnings(prov) + warnings
    if info["latest"]:
        warnings.insert(0, "'latest' is not a registry version (the API 404s on it); "
                           "used the unversioned path, which returns the newest release")
    if body.get("deprecation"):
        warnings.append(f"module is deprecated: {json.dumps(body['deprecation'])}")
    sub_paths = [m.get("path") for m in body.get("submodules", []) or []]
    root = body.get("root", {}) or {}
    if info["submodule"]:
        root = next((m for m in body.get("submodules", []) or []
                     if (m.get("path") or "").strip("/") == info["submodule"]), None)
        if root is None:
            return fail("inspect-module", RegistryError(
                f"no submodule '{info['submodule']}' in {path}; available: "
                + (", ".join(sub_paths) or "none"), EXIT_NOT_FOUND), args.format)
    inputs = [{"name": i.get("name"), "type": i.get("type"), "required": i.get("required"),
               "default": i.get("default"), "description": i.get("description")}
              for i in root.get("inputs", []) or []]
    outputs = [{"name": o.get("name"), "description": o.get("description")}
               for o in root.get("outputs", []) or []]
    totals = {"inputs": len(inputs), "outputs": len(outputs)}
    inputs = _apply_filter(inputs, args.filter)
    outputs = _apply_filter(outputs, args.filter)

    full = {
        "id": body.get("id"), "source": body.get("source"),
        "namespace": info["namespace"], "name": info["name"], "provider": info["provider"],
        "version": body.get("version") or info.get("version"),
        "description": body.get("description"),
        "inputs": inputs, "outputs": outputs,
        "versions": body.get("versions", []),
        "submodule": info["submodule"],
        "submodules": sub_paths,
        # shown = after --filter; total = in the module
        "counts": {"inputs": len(inputs), "outputs": len(outputs),
                   "inputs_total": totals["inputs"], "outputs_total": totals["outputs"]},
    }
    if wanted:
        meta_keys = {"id", "source", "namespace", "name", "provider", "version", "description",
                     "submodule", "submodules"}
        data = {k: v for k, v in full.items()
                if k in wanted or (k in meta_keys and "meta" in wanted)}
        for k in ("namespace", "name", "provider", "version", "submodule"):
            data.setdefault(k, full[k])
    else:
        data = full
    emit("inspect-module", data, prov, warnings, args.format)
    return EXIT_OK


# ---------- provider schemas ----------

def type_str(t) -> str | None:
    """A schema type in cty's JSON form -> HCL spelling.
    "string" -> string; ["list","string"] -> list(string); ["object",{...}] -> object({...})."""
    if t == "dynamic":
        return "any"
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


def _dict(v) -> dict:
    """A schema object, or {} for a missing one. Anything else is a damaged cache."""
    if v is None:
        return {}
    if not isinstance(v, dict):
        raise ValueError(f"expected an object, got {type(v).__name__}")
    return v


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def flatten_block(block: dict, path: str | None = None) -> tuple[list, list]:
    """A schema block -> (attributes, blocks), each item carrying `block`: the dotted
    path of the block it sits in (None = top level).

    Nested blocks (block_types) and nested attributes (nested_type, plugin-framework
    providers) are walked, so `spec.template.spec.container` fields are reachable."""
    attrs, blocks = [], []
    for name, a in sorted(_dict(block.get("attributes")).items()):
        if not isinstance(a, dict):
            raise ValueError(f"attribute {name!r} is not an object")
        here = f"{path}.{name}" if path else name
        item = {"name": name, "block": path,
                "required": bool(a.get("required")), "optional": bool(a.get("optional")),
                "computed": bool(a.get("computed")), "sensitive": bool(a.get("sensitive")),
                "write_only": bool(a.get("write_only")),
                "deprecated": bool(a.get("deprecated")),
                "description": _text(a.get("description"))}
        if a.get("deprecation_message"):
            item["deprecation_message"] = _text(a["deprecation_message"])
        if "nested_type" in a:
            nt = _dict(a["nested_type"])
            item["type"] = f"nested {nt.get('nesting_mode', '?')}"
            sub_a, sub_b = flatten_block({"attributes": _dict(nt.get("attributes"))}, here)
            attrs.append(item)
            attrs += sub_a
            blocks += sub_b
            continue
        item["type"] = type_str(a.get("type"))
        attrs.append(item)
    for name, bt in sorted(_dict(block.get("block_types")).items()):
        if not isinstance(bt, dict):
            raise ValueError(f"block {name!r} is not an object")
        here = f"{path}.{name}" if path else name
        lo, hi = int(bt.get("min_items") or 0), int(bt.get("max_items") or 0)
        inner = _dict(bt.get("block"))
        item = {"name": name, "block": path, "nesting": bt.get("nesting_mode"),
                "min_items": lo, "max_items": hi, "required": lo >= 1,
                "deprecated": bool(inner.get("deprecated")),
                "description": _text(inner.get("description"))}
        if inner.get("deprecation_message"):
            item["deprecation_message"] = _text(inner["deprecation_message"])
        blocks.append(item)
        sub_a, sub_b = flatten_block(inner, here)
        attrs += sub_a
        blocks += sub_b
    return attrs, blocks


def _split_provider(spec: str, namespace: str | None = None) -> tuple[str | None, str]:
    """'ns/name' -> (ns, name); 'name' -> (namespace or None, name). Lowercased: the
    registry and terraform treat provider addresses case-insensitively."""
    spec = spec.strip().strip("/")
    if spec.lower().startswith(DEFAULT_HOST + "/"):
        spec = spec.split("/", 1)[1]
    parts = spec.split("/")
    if len(parts) == 2:
        ns, name = parts
    elif len(parts) == 1:
        ns, name = namespace, parts[0]
    else:
        raise RegistryError(f"--provider must be 'name' or 'namespace/name', got {spec!r}",
                            EXIT_USAGE)
    _check_names(name, *([ns] if ns else []))
    return (ns.lower() if ns else None), name.lower()


def _schema_dir(args) -> Path:
    return Path(args.cache_dir) / "schemas"


def _schema_file(args, ns: str, name: str) -> Path:
    return _schema_dir(args) / f"{ns}__{name}.json"


def _find_schema(args, ns: str | None, name: str) -> tuple[Path | None, list]:
    """The cached schema for a provider: ns__name.json, or the pre-namespace name.json
    (hashicorp only). Without a namespace, any one cached namespace for that name."""
    d = _schema_dir(args)
    if ns:
        cands = [_schema_file(args, ns, name)]
        if ns == "hashicorp":
            cands.append(d / f"{name}.json")
        return next((c for c in cands if c.exists()), None), []
    found = sorted(d.glob(f"*__{name}.json")) if d.is_dir() else []
    legacy = d / f"{name}.json"
    if legacy.exists():
        found.append(legacy)
    if len(found) > 1:
        return None, found
    return (found[0] if found else None), []


def cmd_inspect_resource(args) -> int:
    kind = "data_sources" if args.data_source else "resources"
    noun = "data source" if args.data_source else "resource"
    try:
        _check_filter(args.filter)
        if args.provider:
            ns, name = _split_provider(args.provider)
        else:
            pre = next((p for pre, p in PREFIX_PROVIDER.items()
                        if args.resource.startswith(pre)), None)
            guess = pre or args.resource.split("_", 1)[0]
            ns, name = None, guess.lower()
            if not guess or "_" not in args.resource:
                raise RegistryError(f"cannot infer the provider from '{args.resource}'; "
                                    "pass --provider namespace/name", EXIT_USAGE)
        schema_file, ambiguous = _find_schema(args, ns, name)
        if ambiguous:
            raise RegistryError(
                f"several cached schemas are named '{name}': "
                + ", ".join(p.name for p in ambiguous)
                + "; pass --provider namespace/name", EXIT_USAGE)
        if schema_file is None:
            if ns:
                how = f"Run: registry_helper.py refresh-schema --provider {ns}/{name}"
            else:
                how = (f"Run: registry_helper.py refresh-schema --provider hashicorp/{name} "
                       "for a HashiCorp provider. For any other, pass its namespace, e.g. "
                       f"--provider hetznercloud/hcloud")
            raise RegistryError(f"no cached schema for provider '{name}'. {how}",
                                EXIT_NOT_FOUND)
        schema = _read_json(schema_file)
        if not (isinstance(schema, dict) and isinstance(schema.get(kind), dict)):
            raise RegistryError(f"the cached schema {schema_file} is damaged; run "
                                "refresh-schema again", EXIT_NOT_FOUND)
        res = schema[kind].get(args.resource)
        if not isinstance(res, dict):
            other = "resources" if args.data_source else "data_sources"
            hint = ""
            if args.resource in (schema.get(other) or {}):
                hint = ("; it is a resource: drop --data-source" if args.data_source
                        else "; it is a data source: add --data-source")
            close = [k for k in schema[kind] if args.resource in k or k in args.resource][:5]
            if close and not hint:
                hint = "; close: " + ", ".join(close)
            raise RegistryError(f"{noun} '{args.resource}' not in cached "
                                f"{schema.get('_source') or name} schema{hint}", EXIT_NOT_FOUND)
    except RegistryError as e:
        return fail("inspect-resource", e, args.format)

    try:
        attrs, blocks = flatten_block(res)
    except (ValueError, TypeError) as e:
        return fail("inspect-resource", RegistryError(
            f"the cached schema {schema_file} is damaged ({e}); run refresh-schema again",
            EXIT_NOT_FOUND), args.format)
    warnings = []
    if res.get("deprecated"):
        msg = _text(res.get("deprecation_message"))
        warnings.insert(0, f"this {noun} is deprecated" + (f": {msg}" if msg else ""))
    if any(a["write_only"] for a in attrs):
        warnings.append("write-only attributes (write_only: true) are sent to the provider "
                        "but never stored in state or plan; they need Terraform 1.11 or later")
    age = _age_hours(schema.get("_retrieved_at"))
    if age is None or age > 24 * 30:
        warnings.append(f"the cached schema is {'of unknown age' if age is None else f'{age / 24:.0f} days old'}"
                        f"; refresh-schema --provider {schema.get('_namespace') or ns or 'hashicorp'}"
                        f"/{name} updates it")
    if getattr(args, "refresh", False):
        warnings.append("--refresh does not apply to inspect-resource, which reads the cached "
                        "schema; run refresh-schema to update it")
    if args.block is not None:
        # nested attributes (plugin-framework providers) hold fields too, so they count
        paths = {b["block"] + "." + b["name"] if b["block"] else b["name"] for b in blocks}
        paths |= {a["block"] + "." + a["name"] if a["block"] else a["name"]
                  for a in attrs if str(a.get("type") or "").startswith("nested")}
        wanted = args.block.strip(".")
        if wanted and wanted not in paths:
            return fail("inspect-resource", RegistryError(
                f"no block '{wanted}' in {args.resource}; "
                + _close_list(wanted, sorted(paths)), EXIT_USAGE), args.format)
        attrs = [a for a in attrs if (a["block"] or "") == wanted]
        blocks = [b for b in blocks if (b["block"] or "") == wanted]
    attrs = _apply_filter(attrs, args.filter)
    blocks = _apply_filter(blocks, args.filter)
    source = schema.get("_source") or name
    prov = {"source_url": f"terraform providers schema -json ({source}"
                          + (f" {schema['_version']}" if schema.get("_version") else "") + ")",
            "source_kind": "terraform_provider_schema", "cache_file": str(schema_file),
            "provider_version": schema.get("_version"),
            "retrieved_at": schema.get("_retrieved_at"), "cached": True,
            "age_hours": (lambda a: None if a is None else round(a, 1))(
                _age_hours(schema.get("_retrieved_at")))}
    if not schema.get("_version"):
        warnings.append("this cached schema predates version tracking; refresh-schema "
                        "again to record which provider version it describes")
    emit("inspect-resource", {"resource": args.resource, "kind": noun, "provider": source,
                              "provider_version": schema.get("_version"),
                              "attributes": attrs, "blocks": blocks,
                              "count": len(attrs) + len(blocks)},
         prov, warnings, args.format)
    return EXIT_OK


def _close_list(wanted: str, paths: list) -> str:
    """The blocks to suggest: all of them when few, else the closest, so a big resource
    does not put 10 KB of paths into one error message."""
    if len(paths) <= 20:
        return "blocks: " + (", ".join(paths) or "none")
    import difflib
    close = [p for p in paths if p.endswith("." + wanted) or wanted in p]
    close += [p for p in difflib.get_close_matches(wanted, paths, n=8, cutoff=0.5)
              if p not in close]
    return (f"{len(paths)} blocks; close: " + ", ".join(close[:10]) if close
            else f"{len(paths)} blocks, none close; list them with --format json")


def _lock_version(workdir: str, ns: str, name: str) -> str | None:
    """The provider version terraform selected, from the lock file it wrote."""
    try:
        text = Path(workdir, ".terraform.lock.hcl").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(rf'provider\s+"[^"]*/{re.escape(ns)}/{re.escape(name)}"\s*\{{\s*version\s*=\s*"([^"]+)"',
                  text, re.I)
    return m.group(1) if m else None


@contextlib.contextmanager
def _locked(path: Path):
    """An exclusive lock on a file for the duration of a with-block (POSIX flock).
    Where fcntl does not exist (Windows) it does nothing: runs are then not serialised."""
    try:
        import fcntl
    except ImportError:
        yield
        return
    with open(path, "a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield  # closing the file releases the lock


def _tf_error(stderr: str) -> str:
    """terraform's error, de-boxed and on one line, keeping the part that names the fix
    ("Did you intend to use hetznercloud/hcloud?")."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", stderr or "")  # colour codes
    text = re.sub(r"[╷│╵]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= 1200:
        return text
    hint = re.search(r"Did you intend to use [^?]+\?", text)
    return text[:900] + " ..." + (f" {hint.group(0)}" if hint and hint.start() >= 900 else "")


def cmd_refresh_schema(args) -> int:
    """Dump and cache a provider's schema via the terraform CLI."""
    try:
        ns, name = _split_provider(args.provider, args.namespace or "hashicorp")
        if args.offline:
            raise RegistryError("refresh-schema downloads the provider and cannot run "
                                "--offline", EXIT_USAGE)
        if args.version and not re.fullmatch(r"[0-9A-Za-z.~><=!, -]+", args.version):
            raise RegistryError(f"not a version constraint: {args.version!r}", EXIT_USAGE)
        out = _schema_file(args, ns, name)
        tf = os.environ.get("TERRAFORM_BIN") or "terraform"
        version_line = f'\n      version = "{args.version}"' if args.version else ""
        # terraform's plugin cache is not safe for concurrent use: parallel runs sharing
        # ~/.terraform.d/plugin-cache failed and left a provider binary that no longer ran.
        # So the tool keeps its own cache under --cache-dir and serialises access to it.
        plugins = Path(args.cache_dir) / "plugins"
        plugins.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "TF_PLUGIN_CACHE_DIR": str(plugins), "TF_IN_AUTOMATION": "1"}
        with tempfile.TemporaryDirectory(prefix="terraform-registry-") as td, \
                _locked(plugins / ".lock"):
            Path(td, "main.tf").write_text(
                f'terraform {{\n  required_providers {{\n    p = {{\n'
                f'      source = "{ns}/{name}"{version_line}\n    }}\n  }}\n}}\n',
                encoding="utf-8")
            try:
                subprocess.run([tf, "init", "-input=false", "-no-color", "-backend=false"],
                               cwd=td, env=env, check=True, capture_output=True, text=True,
                               timeout=900)
                res = subprocess.run([tf, "providers", "schema", "-json"], cwd=td, env=env,
                                     check=True, capture_output=True, text=True, timeout=900)
            except FileNotFoundError as e:
                raise RegistryError("terraform CLI not found on PATH (or TERRAFORM_BIN)",
                                    EXIT_NET) from e
            except subprocess.TimeoutExpired as e:
                raise RegistryError(f"terraform timed out: {e}", EXIT_NET) from e
            except subprocess.CalledProcessError as e:
                raise RegistryError(f"terraform failed for {ns}/{name}: "
                                    f"{_tf_error(e.stderr or e.stdout)}", EXIT_NET) from e
            version = _lock_version(td, ns, name)
        try:
            raw = json.loads(res.stdout)
        except ValueError as e:
            raise RegistryError(f"terraform printed a schema that is not JSON: {e}",
                                EXIT_NET) from e
    except RegistryError as e:
        return fail("refresh-schema", e, args.format)

    prov_schemas = raw.get("provider_schemas", {}) or {}
    key = next((k for k in prov_schemas if k.lower().endswith(f"/{ns}/{name}")), None)
    ps = prov_schemas.get(key, {}) if key else {}
    flat = {
        "_provider": name, "_namespace": ns, "_source": key, "_version": version,
        "_retrieved_at": _now(),
        "resources": {k: v.get("block", {}) for k, v in ps.get("resource_schemas", {}).items()},
        "data_sources": {k: v.get("block", {}) for k, v in ps.get("data_source_schemas", {}).items()},
    }
    err = _write_atomic(out, flat)
    if err:
        return fail("refresh-schema", RegistryError(err, EXIT_NET), args.format)
    emit("refresh-schema",
         {"provider": f"{ns}/{name}", "version": version, "resources": len(flat["resources"]),
          "data_sources": len(flat["data_sources"]), "path": str(out)},
         {"source_url": key, "source_kind": "terraform_provider_schema",
          "retrieved_at": flat["_retrieved_at"], "cached": False}, [], args.format)
    return EXIT_OK


def _render_text(command, data, provenance, warnings) -> str:
    lines = []
    if command == "search":
        lines.append(f"{data['count']} module(s) for '{data['query']}'"
                     + (f" [provider={data['provider']}]" if data.get("provider") else ""))
        for m in data["modules"]:
            lines.append(f"  {m['id']}  v{m['version']}  ↓{m.get('downloads', '?')}"
                         + ("  ✓verified" if m.get("verified") else ""))
            if m.get("description"):
                lines.append(f"      {m['description']}")
    elif command == "inspect-module":
        hdr = f"{data.get('namespace')}/{data.get('name')}/{data.get('provider')}"
        if data.get("version"):
            hdr += f"  v{data['version']}"
        if data.get("submodule"):
            hdr += f"  //{data['submodule']}"
        lines.append(hdr)
        if data.get("description"):
            lines.append(f"  {data['description']}")
        if data.get("source"):
            lines.append(f"  source: {data['source']}")
        if data.get("submodules"):
            lines.append("  submodules: " + ", ".join(data["submodules"]))
        for i in data.get("inputs", []):
            req = "required" if i.get("required") else "optional"
            lines.append(f"  in  {i['name']}: {i.get('type')} [{req}]")
        for o in data.get("outputs", []):
            lines.append(f"  out {o['name']}")
        if data.get("versions"):
            lines.append("  versions: " + ", ".join(map(str, data["versions"])))
    elif command == "inspect-resource":
        ver = f" {data['provider_version']}" if data.get("provider_version") else ""
        lines.append(f"{data['resource']} ({data['provider']}{ver}, {data['kind']}): "
                     f"{len(data['attributes'])} attribute(s), {len(data['blocks'])} block(s)")
        for a in data["attributes"]:
            flags = ",".join(f for f in ("required", "optional", "computed", "sensitive",
                                         "write_only", "deprecated") if a.get(f))
            where = f"{a['block']}." if a.get("block") else ""
            lines.append(f"  {where}{a['name']}: {a.get('type')} [{flags}]")
        for b in data["blocks"]:
            where = f"{b['block']}." if b.get("block") else ""
            card = f"min {b['min_items']}" + (f", max {b['max_items']}" if b["max_items"] else "")
            lines.append(f"  block {where}{b['name']}: {b.get('nesting')} [{card}]")
    elif command == "refresh-schema":
        ver = f" {data['version']}" if data.get("version") else ""
        lines.append(f"{data['provider']}{ver}: {data['resources']} resources, "
                     f"{data['data_sources']} data sources -> {data['path']}")
    if provenance:
        lines.append(f"  ({'cache' if provenance.get('cached') else 'live'}: "
                     f"{provenance.get('source_url')})")
    lines.extend(f"  warning: {w}" for w in warnings)
    return "\n".join(lines)


def _global_options(p: argparse.ArgumentParser, *, top: bool) -> None:
    # Declared on the top parser AND on every subcommand, so a flag works on either side of
    # the subcommand. SUPPRESS on the subcommand keeps it from overwriting the top value.
    d = (lambda v: v) if top else (lambda v: argparse.SUPPRESS)
    p.add_argument("--host", default=d(DEFAULT_HOST), help="registry host (for private registries)")
    p.add_argument("--cache-dir", default=d(str(DEFAULT_CACHE)), help="snapshot cache directory")
    p.add_argument("--offline", action="store_true", default=d(False),
                   help="use cache only; never hit the network")
    p.add_argument("--refresh", action="store_true", default=d(False),
                   help="bypass cache and re-fetch")
    p.add_argument("--max-age-hours", type=float, default=d(24.0),
                   help="TTL for moving paths (search, unversioned module); pinned versions never expire")
    p.add_argument("--format", choices=["text", "json"], default=d("text"))


class _Parser(argparse.ArgumentParser):
    """argparse that answers in the JSON envelope when --format json was asked for."""

    def error(self, message):
        argv = sys.argv[1:]
        if any(a == "--format=json" for a in argv) or any(
                a == "--format" and argv[i + 1:i + 2] == ["json"] for i, a in enumerate(argv)):
            sub = self.prog.split()[-1]
            fail(sub if sub != "registry_helper.py" else "registry_helper",
                 RegistryError(message, EXIT_USAGE), "json")
            sys.exit(EXIT_USAGE)
        super().error(message)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="registry_helper.py",
                                description="Provider-agnostic Terraform Registry CLI")
    _global_options(p, top=True)
    sub = p.add_subparsers(dest="command", required=True, title="commands", parser_class=_Parser,
                           metavar="{search,inspect-module,inspect-resource,refresh-schema}")

    def cmd(name, **kw):
        sp = sub.add_parser(name, **kw)
        _global_options(sp, top=False)
        return sp

    s = cmd("search", help="search modules (any provider)")
    s.add_argument("query")
    s.add_argument("--provider", help="filter by provider name, e.g. aws, google, hcloud")
    s.add_argument("--namespace", help="filter by namespace")
    s.add_argument("--limit", type=int, default=10, help="1..100")
    s.set_defaults(func=cmd_search)

    im = cmd("inspect-module", help="inspect a module's inputs/outputs/versions")
    im.add_argument("target", help="namespace/name/provider[/version][//modules/x]")
    im.add_argument("--fields", help="comma list: inputs,outputs,versions,meta")
    im.add_argument("--filter", help="filter inputs/outputs by name, e.g. name~cidr")
    im.set_defaults(func=cmd_inspect_module)

    ir = cmd("inspect-resource",
             help="a resource's or data source's attributes and nested blocks (cached schema)")
    ir.add_argument("resource", help="resource type, e.g. aws_s3_bucket")
    ir.add_argument("--provider", help="'name' or 'namespace/name'; inferred from the "
                                       "resource prefix when its schema is cached")
    ir.add_argument("--data-source", action="store_true", help="the data source, not the resource")
    ir.add_argument("--block", help="only fields directly inside this block (full dotted "
                                    "path, e.g. spec.template); '' = top level")
    ir.add_argument("--filter", help="filter by name, e.g. name~cidr")
    ir.set_defaults(func=cmd_inspect_resource)

    rs = cmd("refresh-schema", help="cache a provider schema via the terraform CLI")
    rs.add_argument("--provider", required=True,
                    help="'namespace/name' (hetznercloud/hcloud) or 'name' for hashicorp")
    rs.add_argument("--namespace", help="provider namespace when --provider is a bare name "
                                        "(default hashicorp)")
    rs.add_argument("--version", help="provider version constraint, e.g. 1.49.0 or ~> 5.0")
    rs.set_defaults(func=cmd_refresh_schema)
    return p


def main(argv=None) -> int:
    if not hasattr(dt, "UTC"):  # datetime.UTC is new in 3.11; older Pythons stop here
        sys.stderr.write(f"registry_helper.py needs Python 3.11 or later; this is "
                         f"{sys.version.split()[0]} ({sys.executable})\n")
        return EXIT_USAGE
    args = build_parser().parse_args(argv)
    if args.offline and args.refresh:
        return fail(args.command, RegistryError("--offline and --refresh contradict each "
                                                "other; pass one", EXIT_USAGE), args.format)
    try:
        cache = Path(args.cache_dir)
        if not str(args.cache_dir).strip() or (cache.exists() and not cache.is_dir()):
            raise RegistryError(f"--cache-dir must be a directory, got {args.cache_dir!r}",
                                EXIT_USAGE)
        return args.func(args)
    except RegistryError as e:
        return fail(args.command, e, args.format)
    except OSError as e:  # anything local the commands did not anticipate: still an envelope
        return fail(args.command, RegistryError(f"local I/O error: {e}", EXIT_NET), args.format)


if __name__ == "__main__":
    sys.exit(main())
