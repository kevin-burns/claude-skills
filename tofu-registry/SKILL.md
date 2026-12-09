---
name: tofu-registry
description: >-
  Search and inspect the OpenTofu Registry (registry.opentofu.org) through its documentation API: find modules, providers, resources and data sources by keyword, list versions, read a module's inputs, outputs and providers, or a resource's documented arguments and attributes (or its exact schema, when the tofu CLI is installed), with no page scraping. Use whenever current OpenTofu module or provider facts are needed for writing or reviewing tofu configurations. Terraform Registry lookups are terraform-registry.
license: MIT
---

# tofu-registry

A stdlib-only CLI (`tofu_registry.py`) over the OpenTofu Registry's documentation API at
`api.opentofu.org/registry/docs`. It fetches the JSON or markdown the registry serves,
keeps the slice you asked for, and caches the payload so the next call can be offline.

## Running the helper

Call it by its **absolute path**. It sits next to this SKILL.md. Your agent gives that
location when the skill loads: Claude Code as a base directory, Codex as a short root name
(for example `r0`) plus a table mapping it to a directory. If you know the directory, set
`TOFUREG_DIR` to it; otherwise the block below looks in the usual install directories for
Claude Code, Codex, OpenCode and GitHub Copilot. Define a `tofureg` function at the start of
each command block; shell state does not carry between tool calls. The name avoids the
`tofu` CLI.

```bash
UV="$(command -v uv || ls "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null | head -1)"
TOFUREG_DIR="${TOFUREG_DIR:-$(ls -d "$HOME/.claude/skills/tofu-registry" "$HOME/.agents/skills/tofu-registry" "$HOME/.copilot/skills/tofu-registry" 2>/dev/null | head -1)}"
tofureg() { "$UV" run python "$TOFUREG_DIR/tofu_registry.py" "$@"; }
tofureg search vpc --type module
```

It needs Python 3.11 or later. If uv is genuinely not installed, plain `python3` takes the same
arguments. If a call fails with `command not found` or `No such file`, fix the runner or set
`TOFUREG_DIR` to this SKILL.md's directory. If plain `python3` fails with
`CERTIFICATE_VERIFY_FAILED`, that Python has no CA certificates (usual for a python.org install
on macOS): use uv, and do not turn certificate checks off. Do not fall back to scraping
registry pages.

## Commands

```bash
# Search: modules, providers, resources, data sources, functions and guides in one ranked list.
tofureg search vpc --type module
tofureg search storage_account --type resource

# Versions of a module (namespace/name/target_system) or a provider (namespace/name).
# Newest first, 20 by default; --limit 0 lists all.
tofureg versions terraform-aws-modules/vpc/aws --limit 5
tofureg versions hashicorp/azurerm

# A module's inputs, outputs and providers. Version optional: the highest stable release is
# used and the output says so. A submodule as in a source address: //modules/<name>.
tofureg inspect-module terraform-aws-modules/vpc/aws --fields inputs --filter name~cidr
tofureg inspect-module 'terraform-aws-modules/vpc/aws/6.9.0//modules/vpc-endpoints' --fields meta

# A resource's or data source's documented fields.
tofureg inspect-resource aws_vpc --section arguments
tofureg inspect-resource azurerm_storage_account --block network_rules
tofureg inspect-resource aws_vpc --data-source --filter name~cidr
tofureg inspect-resource github_repository --provider integrations/github --version 6.4.0

# The exact schema instead of the docs: types, nesting, Required. Needs tofu (below).
tofureg inspect-resource hcloud_server --provider hetznercloud/hcloud --schema
```

Narrowing options:
- `--fields` (modules): `inputs`, `outputs`, `providers`, `versions`, `meta`. An unknown name is
  an error.
- `--filter name~<text>` or a bare substring: matches field names only.
- `--section arguments|attributes|all`.
- `--block <name>`: the full dotted path (`spec.template.spec.container`) or its last segment
  (`container`). `--block ''` keeps top-level fields. A block the doc does not have is a
  usage error (exit 2) that lists the blocks it does have. A last segment that matches
  several blocks returns them all, with a warning naming them.
- `--raw`: also return the section's markdown.
- `--limit` (versions): how many, newest first, default 20, `0` for all. (search): 1 to 10.

Addresses may carry the registry host: `registry.opentofu.org/hashicorp/aws` works.

Global options (`--format json`, `--offline`, `--refresh`, `--cache-dir`, `--max-age-hours`)
work before or after the subcommand.

**Provider inference.** Resource names starting with a hashicorp provider's prefix (`aws_`,
`azurerm_`, `google_`, `kubernetes_`, `vault_`, `time_` and the other hashicorp providers)
resolve to `hashicorp/<name>`. Everything else needs `--provider namespace/name`, because
guessing would fetch the wrong provider. The error tells you how to search for it. For
`google-beta`, pass `--provider hashicorp/google-beta` with the usual `google_` resource name.

## Two sources for resource fields: docs (default) or `--schema`

**The registry has no schema for resources.** It serves each provider's markdown docs as the
provider wrote them, and every provider writes them differently: bullets, tables, flags in
backticks, paths in the field name, nesting shown by indentation, headings or sentences. The
default mode parses that markdown. It reads names and flags well. **Which block a field
belongs to is a best effort**, and on some docs it is wrong.

`--schema` reads the provider's real schema with `tofu providers schema -json`: exact types,
nesting and Required/Optional. Use it whenever placement or types matter, such as writing a
nested block. It needs the `tofu` CLI on `PATH` (or `TOFU_BIN`), downloads the provider binary
once into `<cache-dir>/plugins` (24 MB for hcloud; the large cloud providers are much bigger), and
caches the schema per version, after which `--offline` works. The doc is still fetched to
confirm the name, and its URL is in `provenance.doc_url`.

### Reading docs-mode output

- **A type only where the doc states one.** `doc_type` carries the doc's words (`String`,
  `Block List, Max: 1`, `str`) or `null`. Do not fill it in. Module inputs always carry a
  `type`, because the registry parses the module's own HCL.
- **`required` is `true` or `false` only when the doc's flag says Required or Optional**
  (`(Required)`, `**Required**`, `(string: <required>)`). Otherwise it is `null`: "the doc does
  not say", not "optional". `flags` holds the doc's own words. `computed` is true for Computed
  or Read-Only. Measured against the schema, 2.4% of the docs' own Required/Optional flags
  are wrong (80 of 3,369): the parser reports the doc faithfully, and the doc is mistaken.
- **`block`** is the dotted path of the nested block. **`block_source`** says what placed it:
  `indent`, `name_path` (the doc wrote `a.b` in the name), `schema_heading` ("Nested Schema
  for `a.b`"), `heading` (a backticked heading, with heading levels giving the path),
  `heading_text` (an unmarked heading such as "Network Block" naming a block the doc
  declares), `sentence` ("A `x` block supports"), `other_section`, or `unresolved_heading`
  (under a heading that names no block the doc lists; always `uncertain`).
- **`placement`** is `certain` when the doc's own listing backs the path (for `a.b`, the doc
  lists `a` at the top level and `b` inside `a`) and `uncertain` when it does not. Uncertain
  fields bring a warning. Treat them as "this field exists, its block is a guess" and check
  with `--schema`.
- **`heading`** is the section a field came from. Timeouts are arguments of block `timeouts`.
- **`unparsed`** lists lines that look like fields but were not parsed, with a warning. A
  section that yields nothing comes back raw, with a warning.

### How good docs mode is, measured

`scripts/schema_check.py` compares docs-mode output with `tofu providers schema -json` for the
same version. The parser was tuned on a DEV set of 25 resources and measured on a HOLDOUT set
of 17 it was never tuned on (2026-12-08):

| | fields placed right | wrong and **not** flagged | wrong but flagged `uncertain` |
|---|---|---|---|
| DEV (tuned on) | 2,555 | 79 (3.0%) | 157 |
| HOLDOUT (not tuned on) | 1,770 | 51 (2.8%) | 24 |

These figures apply to these 42 resources only (23 had no silent defect). **They are not
a general error rate.** A black-box test the same day compared nesting-heavy resources with
its own script and found, with no warning: 77 of 158 fields in the two github ruleset
resources, 56 of 421 in 12 linode resources, and 0 of 81 in random and tls. Those layouts
were then fixed and 7 of those resources added to DEV (the github rulesets: 10 left). The worst cases are nested blocks described under
headings or sentences. `placement: certain` means the doc's own field list backs the path,
not that the path is right. **No warning is not proof.** When the block, the type or
Required matters, use `--schema`.

## Caching

Payloads go to `--cache-dir` (default `~/.cache/tofu-registry`).

- **Versioned paths never expire.** A module version or a provider version's docs are
  immutable.
- **Moving paths do:** search results and unversioned indexes (which decide "latest") are
  re-fetched after `--max-age-hours` (default 24). Served from cache, they carry a
  `cache age` warning.
- `--offline` uses the cache only and still serves an expired moving path, with its age.
  `--refresh` re-fetches. The two together are an error.
- A corrupt cache entry is ignored and re-fetched. If the cache cannot be written, the live
  answer still comes back, with a warning that it will not be available offline.

## Network

The tool talks HTTPS to `api.opentofu.org` only. It honours `https_proxy` (an `http://` proxy,
with `user:password@` if needed) and `no_proxy`. TLS is negotiated with `api.opentofu.org`
through the proxy's tunnel, so the certificate check is unchanged.

## Things the registry does that you should know

- **Search returns at most 10 results across all types** and ignores any limit. `--type`
  filters those 10, so a broad query can come back short. Make the query more specific
  (`terraform-aws-modules vpc`) rather than concluding the module does not exist.
- **"Latest" is the highest stable semver, not the first item listed.** With no stable
  release, the highest prerelease is used and a warning says so.
- **Registry notices** (deprecations, for example) are passed through as `registry notice:`
  warnings, with or without `--version`. One kind is dropped: `hashicorp/x` and `opentofu/x`
  share their docs, and the registry tells both "You are using opentofu/x …". Said to someone
  who asked for `hashicorp/x`, that is false.
- A resource that 404s gets close documented names in the error, including typos (`aws_vcp`
  suggests `vpc`).

## What it cannot do

- **No provider functions, guides or provider configuration (`index.md`).** Search lists
  functions and guides, but no command opens them.
- **No list of a provider's resources** beyond the close-name hint on a 404.
- **No module README, examples, resources or dependencies.** Only inputs, outputs,
  providers and submodules.
- **No Terraform Registry.** That is `terraform-registry`: a different API, and the two
  registries can differ on what they list.

It reads the registry and returns facts. It does not write configuration or apply anything.
The only `tofu` it runs is `init` and `providers schema` in a throwaway directory, and only
with `--schema`.

## Output contract

`--format json` emits one envelope, including for argument errors:

```json
{ "ok": true, "command": "...", "data": {},
  "provenance": { "source_url": "...", "source_kind": "opentofu_registry_docs_api",
                  "retrieved_at": "...", "cached": true, "age_hours": 0.0, "moving": false },
  "warnings": [], "error": null }
```

| Exit | Meaning |
|---|---|
| 0 | ok |
| 1 | not found in the registry |
| 2 | usage error |
| 3 | network, registry or local I/O error |
| 4 | `--offline` and not in the cache. This says nothing about whether it exists |

On error, `ok` is `false` and `error` carries `{message, code}`.

## Tests

From this directory:
- `uv run --with pytest python -m pytest tests -q`: offline, and no test can reach the network.
- `python3 scripts/schema_check.py dev`: the real yardstick. Compares docs-mode fields with
  `tofu providers schema -json` for 18 resources and counts silent defects. Needs `tofu` and
  downloads providers into a temp directory (several GB, removed at the end). Tune on `dev`
  only; run `holdout` to measure, and do not tune on what it shows.
- `python3 scripts/live_check.py`: a quicker check that counts missed bullets. It cannot see
  a field in the wrong block.
