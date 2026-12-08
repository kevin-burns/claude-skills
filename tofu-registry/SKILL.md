---
name: tofu-registry
description: >-
  Search and inspect the OpenTofu Registry (registry.opentofu.org) through its documentation API: find modules, providers, resources and data sources by keyword, list versions, read a module's inputs, outputs and providers, or a resource's documented arguments and attributes, with no tofu CLI and no page scraping. Use whenever current OpenTofu module or provider facts are needed for writing or reviewing tofu configurations. Terraform Registry lookups are terraform-registry.
license: MIT
---

# tofu-registry

A stdlib-only CLI (`tofu_registry.py`) over the OpenTofu Registry's documentation API at
`api.opentofu.org/registry/docs`. It fetches the JSON or markdown the registry serves,
keeps the slice you asked for, and caches the payload so the next call can be offline.

## Running the helper

Call it by its **absolute path**. It sits next to this SKILL.md, in the base directory
announced when the skill loads (usually `~/.claude/skills/tofu-registry`). Define a `tofureg`
function at the start of each command block; shell state does not carry between tool calls.
The name avoids the `tofu` CLI.

```bash
UV="$(command -v uv || ls "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null | head -1)"
tofureg() { "$UV" run python "$HOME/.claude/skills/tofu-registry/tofu_registry.py" "$@"; }   # use the announced base dir
tofureg search vpc --type module
```

It needs Python 3.11 or later. If uv is genuinely not installed, plain `python3` takes the same
arguments. If a call fails with `command not found` or `No such file`, fix the runner or the
path. Do not fall back to scraping registry pages.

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
```

Narrowing options:
- `--fields` (modules): `inputs`, `outputs`, `providers`, `versions`, `meta`. An unknown name is
  an error.
- `--filter name~<text>` or a bare substring: matches field names only.
- `--section arguments|attributes|all`.
- `--block <name>`: the full dotted path (`spec.template.spec.container`) or its last segment
  (`container`). `--block ''` keeps top-level fields. A block the doc does not have is an
  error that lists the blocks it does have.

Global options (`--format json`, `--offline`, `--refresh`, `--cache-dir`, `--max-age-hours`)
work before or after the subcommand.

**Provider inference.** Resource names starting with a hashicorp provider's prefix (`aws_`,
`azurerm_`, `google_`, `kubernetes_`, `vault_`, `time_` and the other hashicorp providers)
resolve to `hashicorp/<name>`. Everything else needs `--provider namespace/name`, because
guessing would fetch the wrong provider. The error tells you how to search for it. For
`google-beta`, pass `--provider hashicorp/google-beta` with the usual `google_` resource name.

## Read resource fields as the doc states them

Resource fields come from the provider's **markdown documentation**, not a typed schema. The
docs API does not serve a schema. So:

- **A type only where the doc states one.** Generated docs (a `## Schema` section, as in
  kubernetes, helm, cloudflare, datadog, docker and okta) state one per field, and `doc_type`
  carries it word for word (`String`, `Block List, Max: 1`). Hand-written docs (aws, azurerm,
  azuread, google, github, vault, oci, ibm) do not, and `doc_type` is `null`. Do not fill it in.
  Module inputs always carry a `type`, because the registry parses the module's own HCL.
- **`required` is `true` or `false` only when the doc's flag says Required or Optional.**
  Anything else (`Computed`, or no flag) is `null`, which means "the doc does not say", not
  "optional". `flags` holds the doc's own words, with several paren groups joined by `; `
  (`Optional; Updatable`). `computed` is true when the flag says Computed or the field is
  Read-Only.
- **`block`** is the dotted path of the nested block a field belongs to. It is built from
  indentation, a sentence like "A `x` block supports", or a heading (`### x Block`,
  `### Nested x blocks`, `Nested schema for x`).
- **`heading`** is the section a field came from. A field documented outside the Argument
  Reference (vsphere, vault and newrelic do this) carries its real heading, so you can see
  where it came from.
- **Timeouts** come back as arguments of block `timeouts`.
- An argument documented under the Attribute Reference (it has a Required or Optional flag)
  is returned as an argument.

**When the parse may be incomplete, the output says so.**
- **`unparsed`** lists lines that look like fields but did not become one, and a warning
  says the field list may be incomplete. Read those lines; do not reconstruct the fields
  from memory.
- If a whole section yields no fields, its raw markdown is returned with a warning.
- No warning is strong evidence but not proof of a complete list. For a typed, authoritative
  schema, run `tofu providers schema -json` in an initialised directory.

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

It reads the registry and returns facts. It does not write configuration, run `tofu`, or
apply anything.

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
- `python3 scripts/live_check.py`: fetches 22 real docs across 17 providers and counts the
  bullets the parser missed. Run it after any parser change.
