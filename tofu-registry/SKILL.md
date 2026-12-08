---
name: tofu-registry
description: >-
  Search and inspect the OpenTofu Registry (registry.opentofu.org) through its documentation API: find modules, providers, resources and data sources by keyword, list versions, read a module's inputs, outputs and providers, or a resource's documented arguments and attributes, with no tofu CLI and no page scraping. Use whenever current OpenTofu module or provider facts are needed for writing or reviewing tofu configurations. Terraform Registry lookups are terraform-registry.
license: MIT
---

# tofu-registry

A stdlib-only CLI (`tofu_registry.py`) over the OpenTofu Registry's documentation API at
`api.opentofu.org/registry/docs`. It fetches the JSON or markdown the registry serves,
keeps the slice you asked for, and caches the payload so the next call is offline.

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

If uv is genuinely not installed, the script runs on plain `python3` with the same arguments.
If a call fails with `command not found` or `No such file`, fix the runner or the path. Do not
fall back to scraping registry pages.

## Commands

```bash
# Search: modules, providers, resources, data sources, functions and guides in one ranked list.
tofureg search vpc --type module
tofureg search storage_account --type resource

# Versions of a module (namespace/name/target_system) or a provider (namespace/name).
tofureg versions terraform-aws-modules/vpc/aws --limit 5
tofureg versions hashicorp/azurerm

# A module's inputs, outputs and providers. Version optional (latest stable is resolved and
# said so); a submodule in OpenTofu's own // syntax.
tofureg inspect-module terraform-aws-modules/vpc/aws --fields inputs --filter name~cidr
tofureg inspect-module 'terraform-aws-modules/vpc/aws/6.9.0//vpc-endpoints' --fields meta

# A resource's or data source's documented fields. Provider inferred from common prefixes
# (aws_, azurerm_, google_, kubernetes_, ...); pass --provider namespace/name otherwise.
tofureg inspect-resource aws_vpc --section arguments
tofureg inspect-resource azurerm_storage_account --block network_rules
tofureg inspect-resource aws_vpc --data-source --filter name~cidr
tofureg inspect-resource github_repository --provider integrations/github --version 6.4.0
```

Narrow output with `--fields` (modules: `inputs,outputs,providers,versions,meta`),
`--filter name~<substring>`, `--section arguments|attributes|all` and `--block <name>`
(`--block ''` keeps only top-level fields).

## Read resource fields as the doc states them

Resource fields come from the provider's **markdown documentation**, not a typed schema. The
docs API does not serve one. So:

- **A type only where the doc states one.** Two doc styles exist. Generated docs (a `## Schema`
  section: kubernetes, helm, random, tls, cloudflare, datadog and most newer providers) state
  one per field, and `doc_type` carries it verbatim (`String`, `Block List, Max: 1`). The
  older hand-written style (aws, azurerm, azuread, google, github) does not, and `doc_type` is
  `null`. Do not fill it in. Module inputs always carry a `type`, because the registry parses
  the module's own HCL.
- `required` is `true` or `false` only when the doc's parenthesised flag says Required or
  Optional. When it says something else (`Computed`, or nothing at all) it is `null`, and
  `flags` holds the doc's own words. `null` means "the doc does not say", not "optional".
- `block` names the nested block a field belongs to, from the doc's "A `x` block supports"
  sentence, a `### x Block` heading, or a `### Nested Schema for x` heading.
- If no field is recognised in a section, the command returns that section's raw markdown with
  a warning. Read it; do not reconstruct fields from memory.

For a typed schema, run `tofu providers schema -json` in an initialised directory. That is the
authority this tool approximates from documentation.

## Caching

Payloads go to `--cache-dir` (default `~/.cache/tofu-registry`).

- **Versioned paths never expire.** A module version or a provider version's docs are
  immutable.
- **Moving paths do:** search results and unversioned indexes (which decide "latest") are
  re-fetched after `--max-age-hours` (default 24). Served from cache, they carry a
  `cache age` warning.
- `--offline` uses the cache only and still serves an expired moving path, with its age.
  `--refresh` re-fetches.

## Things the registry does that you should know

- **Search returns at most 10 results across all types** and ignores any limit.
  `--type` filters those 10, so a broad query filtered to `module` can come back short or
  empty. Make the query more specific (`terraform-aws-modules vpc`) rather than concluding
  the module does not exist.
- **"Latest" is the highest stable semver, not the first item listed.** The API happens to
  list newest first, but a backport release would break that.
- **`hashicorp/x` and `opentofu/x` are the same provider docs.** The registry attaches a
  notice saying "You are using opentofu/x instead of hashicorp/x" to both. The CLI drops that
  notice when you asked for `hashicorp/x`, because there it is false. It passes every other
  registry notice through as a `registry notice:` warning.
- A resource that 404s gets a list of close documented names, from the provider version's
  index, in the error.

## Output contract

`--format json` emits one envelope:

```json
{ "ok": true, "command": "...", "data": {},
  "provenance": { "source_url": "...", "source_kind": "opentofu_registry_docs_api",
                  "retrieved_at": "...", "cached": true, "age_hours": 0.0, "moving": false },
  "warnings": [], "error": null }
```

Exit codes: `0` ok, `1` not found, `2` usage, `3` network or registry error. On error,
`ok` is `false` and `error` carries `{message, code}`.

## Scope

Reads the OpenTofu Registry and returns facts. It does not write configuration, run `tofu`,
or apply anything. For the Terraform Registry (registry.terraform.io), use
`terraform-registry`: a different API, and the two registries can differ on what they list.
Tests: `uv run --with pytest python -m pytest tests -q` from this directory, offline.
