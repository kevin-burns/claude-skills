# tofu-registry

Look up OpenTofu modules and providers in the OpenTofu Registry from its documentation API,
without the `tofu` CLI and without scraping pages.

Part of [claude-skills](../README.md).

## What it does

`tofu_registry.py` (standard library only) reads `api.opentofu.org/registry/docs`, keeps the
slice you asked for, and caches the payload.

```bash
tofureg search vpc --type module
tofureg versions terraform-aws-modules/vpc/aws --limit 5
tofureg inspect-module terraform-aws-modules/vpc/aws --fields inputs --filter name~cidr
tofureg inspect-resource azurerm_storage_account --block network_rules
```

- **Search** covers modules, providers, resources, data sources, functions and guides in one
  ranked list. `--type` narrows it.
- **Modules**: inputs with their HCL type, default, required and sensitive flags; outputs;
  required providers; submodules (`.../vpc/aws/6.9.0//modules/vpc-endpoints`). With no
  version, the highest stable release is used and the output says so.
- **Resources and data sources**: the documented arguments and attributes, the nested block
  each belongs to, the heading it came from, and whether the doc calls it Required or
  Optional.

Every fetch is cached with its source URL and retrieval time (`~/.cache/tofu-registry`). A
versioned path is cached for good. Search and "latest" lookups are re-fetched after
`--max-age-hours` (default 24) and carry a cache-age warning when served from cache.
`--offline` never touches the network, `--refresh` bypasses the cache, and `https_proxy` is
honoured.

### Resource fields: documentation by default, the real schema with `--schema`

The OpenTofu docs API serves each provider's resource documentation as markdown, not a typed
schema, and every provider writes it differently: bullet lists with flags before or after the
dash, tables (telmate/proxmox), flags in backticks (nomad), paths in the field name (linode,
mongodbatlas), nesting by indentation (oci, ibm), by heading levels (rancher2), or by a
sentence ("You may specify one `x` block … The block contains:"). The default mode parses all
of these. Names and flags come out reliably; **which block a field belongs to is best effort**.

Every field says how it was placed (`block_source`) and whether the doc's own listing backs
that placement (`placement: certain | uncertain`). Uncertain fields bring a warning.

`--schema` runs `tofu providers schema -json` in a throwaway directory instead and returns the
provider's exact schema: types, nesting, Required/Optional. It needs `tofu` on `PATH` (or
`TOFU_BIN`) and downloads the provider binary once into the cache.

**Measured on 2026-12-08** with `scripts/schema_check.py`, which compares docs-mode output
with the real schema field by field. The parser was tuned on 18 resources (DEV) and then
measured once on 17 it had never seen (HOLDOUT):

| | placed right | wrong, no warning | wrong, flagged `uncertain` |
|---|---|---|---|
| DEV | 2,179 | 72 (3.2%) | 151 |
| HOLDOUT | 1,770 | 64 (3.5%) | 12 |

Most docs came out clean; the misses cluster in providers with unusual layouts. Separately,
73 of 3,063 Required/Optional flags (2.4%) are wrong **in the docs themselves**: the parser
reports what the doc says. When placement, types or Required matter, use `--schema`.

## What it does not do

- It does not write configuration or apply anything. It runs `tofu` only with `--schema`
  (`init` and `providers schema`, in a temporary directory).
- It does not read the Terraform Registry. That is [`terraform-registry`](../terraform-registry),
  a different API. Most modules and providers appear in both, but not all.
- In docs mode it does not infer a field's type when the doc does not state one.
- It does not open provider functions, guides or provider configuration, list a provider's
  resources, or show a module's README, examples, resources or dependencies. Search lists
  functions and guides; nothing opens them yet.
- Search returns at most 10 results, a limit set by the API. A broad query filtered with
  `--type` can come back short; make the query more specific.

## Install

**As part of the collection**, all the skills in one plugin:

```bash
claude plugin marketplace add kevin-burns/claude-skills
claude plugin install claude-skills@kevin-burns
```

**By hand**, if you would rather not use a marketplace: copy the `tofu-registry/` directory
into `~/.claude/skills/`. Everything the skill needs is inside it.

### Check it actually loaded

```bash
claude plugin details claude-skills@kevin-burns
```

`tofu-registry` should be listed under the skills in the component inventory. `claude
--safe-mode` disables plugin-provided skills, so it will not appear in a safe-mode session;
that is not a broken install.

### Prerequisite

Python 3.11 or later and network access to `api.opentofu.org`, directly or through an
`http://` proxy in `https_proxy`. Standard library only; `uv run` or `python3` both work.

## Tests

```bash
uv run --with pytest python -m pytest tofu-registry/tests -q   # offline; no test can reach the network
python3 tofu-registry/scripts/schema_check.py dev              # live, needs tofu: docs vs real schema
python3 tofu-registry/scripts/live_check.py                    # live: missed bullets on 22 real docs
```

The offline fixtures are written for the tests in the shape of each doc style; no provider
documentation is committed. The live check fetches docs to a temporary directory and keeps
nothing.
