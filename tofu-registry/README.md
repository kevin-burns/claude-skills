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
  required providers; submodules in the `//` syntax (`.../vpc/aws/6.9.0//vpc-endpoints`).
  With no version, the highest stable semver is used and the output says so.
- **Resources and data sources**: the documented arguments and attributes, the nested block
  each one belongs to, and whether the doc calls it Required or Optional.

Every fetch is cached with its source URL and retrieval time (`~/.cache/tofu-registry`). A
versioned path is cached for good. Search and "latest" lookups are re-fetched after
`--max-age-hours` (default 24) and carry a cache-age warning when served from cache.
`--offline` never touches the network and `--refresh` bypasses the cache.

### Resource fields come from documentation, not a schema

The OpenTofu docs API serves each provider's resource documentation as markdown. It does not
serve a typed schema, so this tool reports what the doc states:

| Doc style | Seen in | What you get |
|---|---|---|
| Generated `## Schema` section | kubernetes, helm, random, tls, cloudflare, datadog | name, Required/Optional/Read-Only, and the doc's type (`String`, `Block List, Max: 1`) as `doc_type` |
| Hand-written `## Argument Reference` | aws, azurerm, azuread, google, github | name, the doc's own flag (`Required`, `Optional, Default: false`), no type |

When the doc's flag is neither Required nor Optional, `required` is `null`, meaning the doc
does not say. If a section has no field the parser recognises, the raw markdown comes back
with a warning instead of an empty list.

On 2026-12-08 the parser was run against 17 live docs across 10 providers: all 17 parsed with
no raw fallback. That is a sample, not a guarantee. For an authoritative typed schema, run
`tofu providers schema -json`.

## What it does not do

- It does not write configuration, run `tofu`, or apply anything.
- It does not read the Terraform Registry. That is [`terraform-registry`](../terraform-registry),
  a different API. Most modules and providers appear in both, but not all.
- It does not infer a field's type when the doc does not state one.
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

Python 3.11 or later and network access to `api.opentofu.org`. Standard library only; `uv run`
or `python3` both work.

## Tests

```bash
uv run --with pytest python -m pytest tofu-registry/tests -q
```

Offline. The markdown fixtures are written for the tests in the shape of each doc style; no
provider documentation is committed.
