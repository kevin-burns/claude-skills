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

### Resource fields come from documentation, not a schema

The OpenTofu docs API serves each provider's resource documentation as markdown, not a typed
schema. Providers write those docs in several styles, and the parser reads all the ones seen
so far:

| Doc style | Seen in | What you get |
|---|---|---|
| Generated `## Schema` section | kubernetes, helm, cloudflare, datadog, docker, okta | name, Required/Optional/Read-Only, and the doc's type (`String`, `Block List, Max: 1`) as `doc_type` |
| Hand-written `## Argument Reference` | aws, azurerm, azuread, google, github, vault, alicloud, digitalocean | name, the doc's own flag (`Required`, `Optional, Default: false`), no type |
| Hand-written, nested by indentation | oci (tabs), ibm (spaces, "Nested schema for") | as above, with the nesting kept in `block` |

When the doc's flag is neither Required nor Optional, `required` is `null`: the doc does not
say. Lines that look like fields but were not parsed are listed in `unparsed`, with a warning
that the list may be incomplete, so a partial miss is never silent.

**Measured on 2026-12-08** with `scripts/live_check.py`, which fetches 22 docs across 17
providers (aws, azurerm, google, kubernetes, helm, vault, vsphere, oci, ibm, digitalocean,
newrelic, cloudflare, datadog, github, docker, okta, alicloud). It counts the backticked list
items each doc has and the parser did not return:
- **21 docs: 0 missed.**
- **vsphere `virtual_machine`: 12 missed**, all outside its Argument Reference and none with a
  Required/Optional flag. Six read like fields (`ipv4_netmask`, `dns_suffix_list`) or like
  value descriptions (`thin`, `thick`), and are reported in `unparsed`. The other six are
  bare names in a list of settings that force a reboot, which are not fields.

That count does not check block placement or flags. Those were checked by hand on google,
oci, ibm and newrelic, and are pinned by the offline tests. For an authoritative typed schema,
run `tofu providers schema -json`.

## What it does not do

- It does not write configuration, run `tofu`, or apply anything.
- It does not read the Terraform Registry. That is [`terraform-registry`](../terraform-registry),
  a different API. Most modules and providers appear in both, but not all.
- It does not infer a field's type when the doc does not state one.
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
python3 tofu-registry/scripts/live_check.py                    # live: missed bullets on 22 real docs
```

The offline fixtures are written for the tests in the shape of each doc style; no provider
documentation is committed. The live check fetches docs to a temporary directory and keeps
nothing.
