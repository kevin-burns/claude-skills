---
name: terraform-registry
description: >-
  Search and inspect the Terraform Registry through its JSON API for any provider (AWS, azurerm, google, Kubernetes, GitLab and others): find modules by keyword, read a module's inputs, outputs and versions, or a resource's or data source's attributes and nested blocks, without scraping pages. Use whenever current Terraform module or provider facts are needed for writing or reviewing IaC. OpenTofu Registry lookups are tofu-registry.
license: MIT
---

# terraform-registry

`registry_helper.py` is a self-contained CLI that uses the Python standard library only. It
queries the JSON API of the Terraform Registry directly. An agent uses it to get **accurate,
current** module and provider facts in a repeatable way. The tool fetches the structured
payload, keeps the part that you ask for, and gives only that part. It does not read HTML,
crawl full text or put whole pages into the context.

## Running the helper

Call the script by its **absolute path**. Do not use a relative path. The script is in the
same directory as this SKILL.md. You usually work in a different repository, so a bare
`registry_helper.py` does not resolve and the script does not run.

Your agent gives the location of this SKILL.md when it loads the skill. Claude Code gives a
base directory. Codex gives a short root name (for example `r0`) and a table that maps the
root name to a directory. Join them to get the absolute path. If you know the directory, set
`TFREG_DIR` to it. If you do not, the line in the block below looks in the usual install
directories for Claude Code, Codex, OpenCode and GitHub Copilot.

Define a `tfreg` shell function at the **start of each command block**, then call it:

- A function passes arguments correctly in bash and zsh. A `VAR="…"; $VAR` string does not,
  because zsh does not split a plain `$VAR` into words.
- The name `tfreg` does not collide with the `terraform` CLI.
- Shell state does not continue from one tool call to the next. Declare `tfreg` again in
  each block, or write the full `uv run python <path> …`.

```bash
# uv is the preferred runner. Resolve it even when it isn't on a bare PATH — non-interactive
# shells often drop ~/.local/bin or the Homebrew bin, which is the usual cause of
# `uv: command not found`:
UV="$(command -v uv || ls "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null | head -1)"
TFREG_DIR="${TFREG_DIR:-$(ls -d "$HOME/.claude/skills/terraform-registry" "$HOME/.agents/skills/terraform-registry" "$HOME/.copilot/skills/terraform-registry" 2>/dev/null | head -1)}"
tfreg() { "$UV" run python "$TFREG_DIR/registry_helper.py" "$@"; }
tfreg search vpc --provider aws --limit 5   # confirms the runner + path resolve
```

The script uses the standard library only. If uv is really not installed, use plain python3
as the runner, with the same arguments:
`tfreg() { python3 "$TFREG_DIR/registry_helper.py" "$@"; }`.

If a call fails with `command not found`, uv did not resolve. If it fails with
`No such file or directory`, the path is wrong: set `TFREG_DIR` to the directory of this
SKILL.md. If plain python3 fails with `CERTIFICATE_VERIFY_FAILED`, that Python has no CA
certificates (this is usual for a python.org install on macOS). Use uv as the runner. Do not
turn off certificate checks. Do not scrape the HTML of
registry.terraform.io instead. This client gives the JSON of the registry directly, and
that is its purpose.

## Two data planes (important)

| You want | Source | Command |
|---|---|---|
| Find a module / its inputs, outputs, versions | Registry **v1 JSON API** (provider-agnostic) | `search`, `inspect-module` |
| A resource's or data source's attributes and nested blocks (e.g. `aws_s3_bucket`) | **`terraform providers schema -json`** dump (the registry API does **not** serve schemas) | `refresh-schema`, then `inspect-resource` |

The module side works for all providers in the same way. The provider is only a path or
query parameter. The resource-schema side needs the `terraform` CLI one time to cache the
schema of a provider. After that, lookups are offline.

## Commands

`tfreg` is the function from *Running the helper* above. If this is a new command block,
declare it again at the top of the block.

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

The global options (`--format`, `--offline`, `--refresh`, `--cache-dir`, `--max-age-hours`,
`--host`) work before or after the subcommand.

### Resource schemas

- **Nested blocks are included.**
  - `attributes` lists each attribute. Each attribute has `block`: the dotted path of the
    block that contains it (`null` = top level).
  - `blocks` lists each nested block, with its nesting mode and `min_items`/`max_items`.
    `required` is `min_items >= 1`. `max_items: 0` means no maximum.
  - A nested attribute (from a plugin-framework provider) has the type `nested <mode>`. Its
    children are attributes with that attribute's path as their `block`.
- **`--block <path>`** keeps only the items directly in that block or nested attribute, for
  example `--block spec.template` or `--block meta`. `--block ''` keeps the top level. An
  unknown block is a usage error. The error lists the blocks, or the closest ones when the
  resource has many.
- **`--data-source`** reads the data source with that name, not the resource.
- **Deprecation.** A deprecated resource or data source gives a warning with the provider's
  message. A deprecated attribute or block has `deprecated: true` and, when the provider
  supplies one, `deprecation_message`.
- **Write-only attributes** have `write_only: true`. The provider receives them, but they are
  not stored in state or plan. They need Terraform 1.11 or later. A resource with write-only
  attributes also gives a warning.
- **Each namespace has its own cache file** (`schemas/<namespace>__<name>.json`). Thus
  `bpg/proxmox` and `telmate/proxmox` can both be in the cache.
- **`refresh-schema --provider`** takes `namespace/name`. A bare name means
  `hashicorp/<name>` (or the namespace in `--namespace`). If terraform cannot find the
  provider, the error contains the terraform hint ("Did you intend to use
  hetznercloud/hcloud?").
- **The provider version is recorded** from the lock file that terraform writes. The output
  and the provenance show it.
  - `--version` is a terraform version constraint. `1.49.0` selects that version. A range
    such as `~> 1.49` selects the newest version in the range.
  - A schema in the cache from before version tracking has no version. A warning tells you
    to refresh it.
- **Schema age.** A cached schema does not expire. When it is more than 30 days old, or its
  age is unknown, a warning shows the `refresh-schema` command. `--refresh` does not apply
  to `inspect-resource`. Use `refresh-schema` to update a schema.
- **Inference.** Without `--provider`, the prefix of the resource name gives the provider
  name (`hcloud_server` -> `hcloud`). The tool uses the cached namespace for that name. If
  two namespaces with that name are in the cache, the tool gives an error and asks for
  `namespace/name`.
- **`refresh-schema` requirements:** `--provider`, network access, and the `terraform` CLI
  (or `TERRAFORM_BIN`). It does not run with `--offline`. It downloads the provider binary,
  which is large for the big cloud providers.
- **Plugin directory.** `refresh-schema` keeps provider binaries in
  `<cache-dir>/plugins`, not in your terraform plugin cache. It locks that directory, so
  parallel runs on the same cache directory wait for each other. (Parallel runs that shared
  `~/.terraform.d/plugin-cache` failed, and left a provider binary that did not run.) On
  Windows there is no lock.

### Token-efficiency levers

- `--fields inputs,outputs,versions,meta` gives only the sections that you need.
- `--filter name~<substr>` (or a bare substring) keeps only the items whose name contains
  the text. It does not include the children of a matched block. These are usage errors:
  `name=x`, `type~x`, an empty filter, and an unknown `--fields` name.
- These options operate **locally on the fetched payload**. Thus you use tokens only for the
  part that you keep.

## Determinism & caching (the source-snapshot pattern)

The tool writes each fetch to a snapshot cache on disk (`--cache-dir`, default
`~/.cache/terraform-registry`). The next call reads it from there.

- **Pinned versions never expire. Moving paths expire.** The tool fetches an unversioned
  module ("latest") or a search again when its cached copy is older than `--max-age-hours`
  (default 24). From the cache, it has a `cache age` warning. This is important for AVM 0.x
  modules, which rename inputs in patch releases.
- `.../latest` is not a registry version, because the API gives a 404 for it. The CLI uses
  the unversioned path and tells you in `warnings`.
- When the registry payload has a `deprecation` that is not null, the tool gives a
  `module is deprecated` warning.
- `--offline` uses the cache only and never uses the network. It gives an error if a
  payload is not in the cache. It gives an expired moving path, with its age in the warning.
- `--refresh` ignores the cache, fetches again, and caches the new payload. It applies to
  `search` and `inspect-module`.
- To make a fact stable, inspect a specific version (`.../aws/5.8.1`) and commit the cached
  payload. That snapshot is then a stable fact that you can cite. See the `source-snapshot`
  skill. A version must be `MAJOR.MINOR.PATCH` without a leading `v`. The registry gives a
  404 for `v5.8.1`.
- The tool ignores a damaged cache file and fetches again. With `--offline`, a damaged file
  is a cache miss. A damaged schema file gives an error that tells you to run
  `refresh-schema`. If the tool cannot write the cache, it still gives the live answer, with
  a warning.
- Module `required` is the registry's own reading of the module. A black-box check found
  an input whose `variables.tf` has `default = null` but which the registry marks as
  required. If an input is unexpectedly required, read the module source.
- `counts` in `inspect-module` has two values for each section: the number shown after
  `--filter` (`inputs`, `outputs`) and the number in the module (`inputs_total`,
  `outputs_total`). `counts` is present only when you do not use `--fields`.

## Output contract

`--format json` (for agents) gives a stable envelope:

```json
{ "ok": true, "command": "...", "data": {...},
  "provenance": { "source_url": "...", "source_kind": "registry_module_api|terraform_provider_schema",
                  "retrieved_at": "...", "cached": true, "age_hours": 3.2, "moving": true },
  "warnings": [], "error": null }
```

`--format text` (the default) is for people to read.

| Exit | Meaning |
|---|---|
| 0 | ok |
| 1 | not found, which includes `--offline` with nothing in the cache |
| 2 | usage error |
| 3 | network, registry, terraform or local I/O error |

With `--format json`, every error gives the envelope with `ok: false`, and `error` contains
`{message, code}`. This includes argument errors. The script needs Python 3.11 or later. An
older Python gives a one-line message in plain text (not JSON) and exit 2.

## How it fits the fleet

- It is a **producer** for the `source-snapshot` skill. Its cached payloads are the
  snapshots.
- It is a **tier-1/2 source** for the `fact-verifier` agent. That agent can cite a module
  input or a resource attribute from a cached payload, repeatably and offline. It does not
  need to guess or scrape.
- Keep project-specific logic (catalog audit, scaffolding, organisation conventions) in
  your project repository, and call this generic client from it.

## Scope

This is the generic registry client only. It does not edit code, write Terraform or apply
changes. It reads the registry and gives facts. There are two offline test sets:
`evals/` (`cd evals && uv run python grade.py`) and
`uv run --with pytest python -m pytest tests -q`.
