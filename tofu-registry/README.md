# tofu-registry

Look up OpenTofu modules and providers in the OpenTofu Registry through its documentation
API. The tool does not scrape pages. The `tofu` CLI is optional.

Part of [claude-skills](../README.md).

## What it does

`tofu_registry.py` uses the Python standard library only. It reads
`api.opentofu.org/registry/docs`, keeps the part that you ask for, and caches the payload.

```bash
tofureg search vpc --type module
tofureg versions terraform-aws-modules/vpc/aws --limit 5
tofureg inspect-module terraform-aws-modules/vpc/aws --fields inputs --filter name~cidr
tofureg inspect-resource azurerm_storage_account --block network_rules
```

- **Search** gives modules, providers, resources, data sources, functions and guides in one
  ranked list. Use `--type` to make the list smaller.
- **Modules**: the tool gives these items:
  - inputs, with their HCL type, default, required flag and sensitive flag
  - outputs
  - required providers
  - submodules (`.../vpc/aws/6.9.0//modules/vpc-endpoints`)

  If you do not give a version, the tool uses the highest stable release. The output tells
  you which release it used.
- **Resources and data sources**: the tool gives the documented arguments and attributes.
  For each field, it also gives the nested block, the source heading, and the Required or
  Optional flag from the doc.

The tool caches each fetch with its source URL and retrieval time, in
`~/.cache/tofu-registry`. A versioned path stays in the cache permanently. The tool fetches
search results and "latest" lookups again after `--max-age-hours` (default 24). When these
come from the cache, they have a cache-age warning.

- `--offline` does not use the network.
- `--refresh` ignores the cache.
- The tool uses the proxy in `https_proxy`.

### Resource fields: documentation by default, the real schema with `--schema`

The OpenTofu docs API does not give a typed schema. It gives the resource documentation of
each provider as markdown. Each provider writes this markdown in a different layout:

- bullet lists, with the flag before or after the dash
- tables (telmate/proxmox)
- flags in backticks (nomad)
- paths in the field name (linode, mongodbatlas)
- nesting by indentation (oci, ibm)
- nesting by heading levels (rancher2)
- nesting by a sentence ("You may specify one `x` block … The block contains:")

The default mode reads all of these layouts. The field names and flags are reliable. **The
block of a field is best effort.**

Each field shows how the tool found its block (`block_source`). Each field also shows if the
doc's own field list supports that block (`placement: certain | uncertain`). The tool gives
a warning for each uncertain field.

`--schema` uses a different source. It runs `tofu providers schema -json` in a temporary
directory and gives the exact schema of the provider: types, nesting and Required/Optional.
It needs `tofu` on `PATH` (or `TOFU_BIN`). It downloads the provider binary into the cache
one time.

**Measured on 2026-12-08** with `scripts/schema_check.py`. This script compares the
docs-mode output with the real schema, field by field. We tuned the parser on 25 resources
(DEV). We measured it on 17 resources that we did not tune on (HOLDOUT):

| | placed right | wrong, no warning | wrong, flagged `uncertain` |
|---|---|---|---|
| DEV | 2,555 | 79 (3.0%) | 157 |
| HOLDOUT | 1,770 | 51 (2.8%) | 24 |

These figures apply to these 42 resources only. They are not a general error rate. The
error rate depends on the doc layout:

- 23 of the 42 docs had no wrong fields without a warning.
- A black-box test on the same day used its own comparison script on resources with much
  nesting. Before the fixes, it found these wrong fields without a warning:
  - `github_repository_ruleset` and `github_organization_ruleset`: 77 of 158 fields
  - 12 linode resources: 56 of 421 fields
  - 5 random and tls resources: 0 of 81 fields

  We fixed the parser for these layouts and added 7 of these resources to DEV. After the
  fixes, the two github resources had 10 wrong fields without a warning. Do not use the
  DEV figures as an error rate for these resources, because we tuned on them.

`placement: certain` means that the doc's own field list supports the block. It does not
mean that the block is correct.

A different problem: 80 of 3,369 Required/Optional flags (2.4%) are wrong **in the docs
themselves**. The parser gives what the doc says.

When the block, the type or the Required flag is important, use `--schema`.

## What it does not do

- It does not write configuration. It does not apply changes. It runs `tofu` only with
  `--schema` (`init` and `providers schema`, in a temporary directory).
- It does not read the Terraform Registry. For that registry, use
  [`terraform-registry`](../terraform-registry), which uses a different API. Most modules and
  providers are in both registries, but not all.
- In docs mode, it does not guess the type of a field when the doc does not give a type.
- It does not open these items:
  - provider functions, guides or provider configuration
  - a list of the resources of a provider
  - the README, examples, resources or dependencies of a module

  Search shows functions and guides, but no command opens them.
- Search gives a maximum of 10 results. The API sets this limit. If you filter a broad query
  with `--type`, you can get fewer results. In that case, make the query more specific.

## Install

**As part of the collection**, with all the skills in one plugin:

```bash
claude plugin marketplace add kevin-burns/claude-skills
claude plugin install claude-skills@kevin-burns
```

**By hand**, without a marketplace: copy the `tofu-registry/` directory into
`~/.claude/skills/`. The directory contains all the files that the skill needs.

### Make sure that it loaded

```bash
claude plugin details claude-skills@kevin-burns
```

Expect `tofu-registry` in the list of skills in the component inventory.

`claude --safe-mode` disables the skills that plugins supply. Thus `tofu-registry` does not
show in a safe-mode session. This does not mean that the installation is broken.

### Prerequisite

- Python 3.11 or later.
- Network access to `api.opentofu.org`, direct or through an `http://` proxy in
  `https_proxy`.

The tool uses the standard library only. You can run it with `uv run` or with `python3`.

## Tests

```bash
uv run --with pytest python -m pytest tofu-registry/tests -q   # offline; no test can reach the network
python3 tofu-registry/scripts/schema_check.py dev              # live, needs tofu: docs vs real schema
python3 tofu-registry/scripts/live_check.py                    # live: missed bullets on 22 real docs
```

We wrote the offline fixtures for the tests. Each fixture has the shape of one doc layout.
The repository contains no provider documentation. The live check fetches docs into a
temporary directory and keeps nothing.
