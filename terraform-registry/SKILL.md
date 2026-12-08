---
name: terraform-registry
description: >-
  Search and inspect the Terraform Registry through its JSON API for any provider (AWS, azurerm, google, Kubernetes, GitLab and others): find modules by keyword, read a module's inputs, outputs and versions, or a resource's or data source's attributes and nested blocks, without scraping pages. Use whenever current Terraform module or provider facts are needed for writing or reviewing IaC. OpenTofu Registry lookups are tofu-registry.
license: MIT
---

# terraform-registry

A self-contained CLI (`registry_helper.py`, stdlib-only) that queries the Terraform
Registry's JSON API directly. It exists so an agent can get **accurate, current**
module/provider facts deterministically — fetch the structured payload, filter to the
slice you need, return that. No HTML, no full-text crawl, no page-dump into context.

## Running the helper

Call the script by its **absolute path** — never a bare relative one. It sits next to this
SKILL.md, in the base directory announced when the skill loads (usually
`~/.claude/skills/terraform-registry`, or a plugin path if installed that way). You'll normally
be working inside some *other* repo, so a bare `registry_helper.py` won't resolve and the
script never runs. Define a `tfreg` shell function at the **start of each command block**, then
call it. Two deliberate choices: a function (not a `VAR="…"; $VAR` string) passes arguments
correctly under both bash and zsh — a plain `$VAR` doesn't word-split in zsh — and the name
`tfreg` avoids colliding with the `terraform` CLI. Shell state doesn't persist between separate
tool calls, so re-declare `tfreg` in every block (or write the full `uv run python <path> …`).

```bash
# uv is the preferred runner. Resolve it even when it isn't on a bare PATH — non-interactive
# shells often drop ~/.local/bin or the Homebrew bin, which is the usual cause of
# `uv: command not found`:
UV="$(command -v uv || ls "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null | head -1)"
tfreg() { "$UV" run python "$HOME/.claude/skills/terraform-registry/registry_helper.py" "$@"; }   # use the announced base dir
tfreg search vpc --provider aws --limit 5   # confirms the runner + path resolve
```

The script is stdlib-only, so if (and only if) uv is genuinely not installed you can swap the
runner for plain python3 — same arguments:
`tfreg() { python3 "$HOME/.claude/skills/terraform-registry/registry_helper.py" "$@"; }`.

If a call fails with `command not found` (uv unresolved) or `No such file or directory` (wrong
path), fix the runner/path — re-resolve uv as above, or use the announced base directory. Don't
fall back to scraping registry.terraform.io's HTML: this client returns the registry's JSON
directly, which is the entire point.

## Two data planes (important)

| You want | Source | Command |
|---|---|---|
| Find a module / its inputs, outputs, versions | Registry **v1 JSON API** (provider-agnostic) | `search`, `inspect-module` |
| A resource's or data source's attributes and nested blocks (e.g. `aws_s3_bucket`) | **`terraform providers schema -json`** dump (the registry API does **not** serve schemas) | `refresh-schema`, then `inspect-resource` |

The module side works for any provider with no special-casing — the provider is just a
path/query parameter. The resource-schema side needs the `terraform` CLI once to cache a
provider's schema; after that, lookups are offline.

## Commands

`tfreg` is the function defined in *Running the helper* above — re-declare it at the top of the
block if this is a fresh command (shell state doesn't carry over between tool calls).

```bash
# Search modules (any provider). --provider/--namespace narrow it; --limit caps results.
tfreg search vpc --provider aws --limit 5
tfreg search network --provider google
tfreg search keyvault --provider azurerm

# Inspect a module: namespace/name/provider[/version][//modules/x]. Project + filter to stay small.
tfreg inspect-module terraform-aws-modules/vpc/aws --fields inputs --filter name~cidr
tfreg inspect-module Azure/avm-res-keyvault-vault/azurerm --fields meta,outputs
# A submodule, in Terraform's own // syntax; `--fields meta` lists the submodule paths.
tfreg inspect-module 'terraform-aws-modules/eks/aws/21.30.2//modules/karpenter' --fields inputs

# Resource schemas (cache one first; give namespace/name for non-hashicorp providers):
tfreg refresh-schema --provider hashicorp/google
tfreg refresh-schema --provider hetznercloud/hcloud --version 1.49.0
tfreg inspect-resource google_storage_bucket --filter name~location
tfreg inspect-resource kubernetes_deployment --block spec.template.spec.container
tfreg inspect-resource hcloud_servers --data-source
```

Global options (`--format`, `--offline`, `--refresh`, `--cache-dir`, `--max-age-hours`,
`--host`) work before or after the subcommand.

### Resource schemas

- **Nested blocks are included.** `attributes` lists every attribute, each with `block`: the
  dotted path of the block it sits in (`null` = top level). `blocks` lists every nested block
  with its nesting mode and `min_items`/`max_items` (`required` is `min_items >= 1`). Nested
  attributes (plugin-framework providers) have type `nested <mode>` and their children are
  listed under them. `--block <path>` keeps only what sits directly in that block; `--block ''`
  keeps the top level. An unknown block is a usage error that lists the real ones.
- **`--data-source`** reads the data source of that name instead of the resource.
- **Providers are cached per namespace** (`schemas/<namespace>__<name>.json`), so
  `bpg/proxmox` and `telmate/proxmox` can both be cached. `refresh-schema --provider` takes
  `namespace/name`; a bare name means `hashicorp/<name>`. If terraform cannot find it, its
  own hint ("Did you intend to use hetznercloud/hcloud?") is in the error.
- **The provider version is recorded** from the lock file terraform writes, and shown in
  the output and provenance. `--version` pins it. A schema cached before this change has no
  version and says so in a warning; refresh it.
- **Inference.** Without `--provider`, the resource prefix names the provider (`hcloud_server`
  -> `hcloud`) and any cached namespace for that name is used. If two namespaces are cached
  under one name, that is an error asking for `namespace/name`.
- `refresh-schema` needs `--provider`, the network and the `terraform` CLI (or
  `TERRAFORM_BIN`); it refuses `--offline`. It downloads the provider binary, which for the
  large cloud providers is big.

### Token-efficiency levers
- `--fields inputs,outputs,versions,meta` — return only the sections you need.
- `--filter name~<substr>` (or a bare substring) — keep only items whose name matches.
  Anything else (`name=x`, `type~x`, an empty filter) is a usage error, as is an unknown
  `--fields` name.
- These run **locally on the fetched payload**, so you pay tokens only for the slice.

## Determinism & caching (the source-snapshot pattern)

Every fetch is written to an on-disk snapshot cache (`--cache-dir`, default
`~/.cache/terraform-registry`) and re-read on the next call.

- **Pinned versions never expire; moving paths do.** An unversioned module ("latest") or a
  search is re-fetched once its cached copy is older than `--max-age-hours` (default 24).
  Served from cache, it carries a `cache age` warning. This matters for AVM 0.x modules,
  which rename inputs on patch releases.
- `.../latest` is not a registry version (the API 404s on it). The CLI treats it as the
  unversioned path and says so in `warnings`.
- A non-null `deprecation` in the registry payload becomes a `module is deprecated` warning.
- `--offline` — use the cache only; never touch the network. Errors if a payload isn't
  cached; serves an expired moving path with its age in the warning.
- `--refresh` — bypass the cache and re-fetch (then re-cache).
- Pin behavior by inspecting a specific version (`.../aws/5.8.1`) and committing the cached
  payload — that snapshot becomes a stable, citable fact. See the `source-snapshot` skill.
  A version must be `MAJOR.MINOR.PATCH` with no leading `v` (the registry 404s on `v5.8.1`).
- A damaged cache file is ignored and re-fetched (or, `--offline`, treated as a miss). If
  the cache cannot be written the live answer still comes back, with a warning.
- Module `required` is the registry's own reading of the module. A black-box check found an
  input whose `variables.tf` has `default = null` listed as required, so for a surprising
  required input, read the module source.
- `counts` in `inspect-module` holds both what is shown after `--filter` (`inputs`,
  `outputs`) and what the module has (`inputs_total`, `outputs_total`).

## Output contract

`--format json` (for agents) emits a stable envelope:

```json
{ "ok": true, "command": "...", "data": {...},
  "provenance": { "source_url": "...", "source_kind": "registry_module_api|terraform_provider_schema",
                  "retrieved_at": "...", "cached": true, "age_hours": 3.2, "moving": true },
  "warnings": [], "error": null }
```

`--format text` (default) is human-readable. Exit codes: `0` ok · `1` not-found (including
`--offline` with nothing cached) · `2` usage · `3` network, registry, terraform or local I/O
error. It needs Python 3.11 or later; an older Python gets a one-line message and exit 2. On error with `--format json`, `ok` is `false` and
`error` carries `{message, code}`.

## How it fits the fleet

- A concrete **producer** for the `source-snapshot` skill (its cached payloads are the
  snapshots).
- A **tier-1/2 source** for the `fact-verifier` agent: it can cite a module input or a
  resource attribute from a cached payload — deterministically and offline — instead of
  guessing or scraping.
- Keep project-specific logic (catalog audit, scaffolding, org conventions) in your
  project repo and have it call this generic client.

## Scope

This is the generic registry client only. It does not edit code, write Terraform, or
apply anything — it reads the registry and returns facts. Tests, both offline: `evals/`
(`cd evals && uv run python grade.py`) and `uv run --with pytest python -m pytest tests -q`.
