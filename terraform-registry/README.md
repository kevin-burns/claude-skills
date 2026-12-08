# terraform-registry

Get accurate, current Terraform module and provider facts from the JSON API of the
registry. The tool does not scrape HTML and does not put whole pages into the context.

Part of [claude-skills](../README.md).

## What it does

`registry_helper.py` uses the Python standard library only. It fetches the structured
payload, filters it locally, and gives only the part that you ask for. It works with all
providers: AWS, `google`, `azurerm`, GitLab, OpenStack, Kubernetes and the others are only
a path or query parameter.

```bash
tfreg search vpc --provider aws --limit 5
tfreg inspect-module terraform-aws-modules/vpc/aws --fields inputs --filter name~cidr
tfreg inspect-resource google_storage_bucket --filter name~location
tfreg inspect-resource kubernetes_deployment --block spec.template.spec.container
```

`--fields` and `--filter` operate on the payload that the tool already fetched. Thus you
use tokens only for the part that you keep. That is the purpose of the skill. The full input
list of a module can have hundreds of entries, and you usually want four of them.

The tool caches each fetch as a snapshot with its provenance (`~/.cache/terraform-registry`
by default). Thus repeated calls are offline and use no tokens for the fetch.

- A pinned version stays in the cache permanently.
- A moving path (a search, or an unversioned module, that is "latest") is fetched again
  after `--max-age-hours` (default 24). When it comes from the cache, it has a cache-age
  warning.
- `--offline` does not use the network.
- `--refresh` ignores the cache.
- Submodules use the `//` syntax of Terraform (`.../eks/aws/21.30.2//modules/karpenter`).

### Two data planes, and the difference matters

| You want | Where it comes from | Command |
|---|---|---|
| A module's inputs, outputs, versions | Registry **v1 JSON API** | `search`, `inspect-module` |
| A resource's or data source's attributes and nested blocks (`aws_s3_bucket`) | **`terraform providers schema -json`** | `refresh-schema`, then `inspect-resource` |

The registry API does **not** give resource schemas. For that half, the tool needs the
`terraform` CLI one time for each provider, to fill the cache. After that, lookups are
offline.

- Each field has the dotted path of the nested block that contains it.
- The cached schema records the provider version.
- The output shows deprecated resources and attributes, with the provider's message, and
  marks write-only attributes.
- Each namespace has its own cache file. For a provider outside `hashicorp`, give
  `namespace/name` (`hetznercloud/hcloud`).
- `refresh-schema` keeps provider binaries in its own directory in the cache, and parallel
  runs wait for each other. It does not use your terraform plugin cache.

**Fixed on 2026-12-08:** before this date, `inspect-resource` gave only top-level
attributes. It dropped all nested blocks and gave no warning (`kubernetes_deployment`
showed 2 fields and no `spec`). Check again any answer about a nested argument that came
from an earlier version of this tool.

## What it does NOT do

- **It does not write, edit or apply Terraform.** It reads the registry and gives facts.
- **It does not scrape.** If a call fails, correct the runner or the path. Do not use the
  HTML of `registry.terraform.io` instead, because that defeats the design.
- **It does not judge module quality.** Search gives the order that the registry gives. You
  decide if a module is well maintained.
- **It contains no organisation-specific logic.** Catalog audits, scaffolding and house
  conventions belong in your own repository, which calls this tool as a generic client.

## Requirements

- Python 3.11 or later. `uv` is preferred. The script uses the standard library only, so
  `python3` also works.
- The `terraform` CLI, **only** for `refresh-schema`. The module side does not need it.
- Network access for the first fetch of each payload. After that, all calls can use
  `--offline`.

Call the script by its **absolute path**. You usually work in a different repository, and
there a relative path does not resolve and gives no clear error. [`SKILL.md`](./SKILL.md)
has the `tfreg` shell-function recipe, and tells why it is a function and not a variable.

## Output contract

`--format json` gives a stable envelope with a `provenance` block. The block contains
`source_url`, `source_kind`, `retrieved_at`, and whether the answer came from the cache.
Thus you can cite a fact, not only state it. Errors, including argument errors, also come
back as the envelope. `--format text` (the default) is for people to read.

Exit codes: `0` ok, `1` not found, `2` usage, `3` network, registry, terraform or local
error.

## How it fits

It is a **producer** for [`source-snapshot`](../source-snapshot): its cached payloads are
snapshots. It is also a source that you can cite when you check facts about IaC. To make a
fact stable, inspect a specific version (`.../aws/5.8.1`) and commit the cached payload.
That snapshot is then a stable fact that you can quote.

There are two offline test sets: `cd evals && uv run python grade.py` and
`uv run --with pytest python -m pytest terraform-registry/tests -q`.
