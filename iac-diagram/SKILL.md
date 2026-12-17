---
name: iac-diagram
description: >-
  Draw an editable draw.io architecture diagram of an existing Terraform, OpenTofu or Terragrunt codebase from the code itself: tgreach reads the HCL, this skill places each unit or resource in landing-zone bands with official cloud icons and draws the real output-to-input links, marking what could not be read. No state, plan or cloud credentials. Use when asked to draw, diagram or visualise the architecture of an IaC repo, landing zone or Terragrunt tree. Azure, AWS and GCP. A flowchart or a diagram from a description is drawio or excalidraw-diagram.
license: MIT
---

# iac-diagram

Turns an IaC tree into a `.drawio` file someone can keep editing, and a PNG for a deck. The
picture comes from the same HCL that deploys the estate, so it matches the code on the day it
is drawn.

Two tools, split on purpose:

- **tgreach** reads the code (facts): `tgreach graph --json`. No HCL is parsed here.
- **`scripts/diagram.py`** decides how it looks (presentation): cloud, bands, icons, layout,
  draw.io XML. Standard library only.

## Before you start

- `tgreach` v0.2.0 or later: `brew install kevin-burns/tap/tgreach`, or a binary from
  <https://github.com/kevin-burns/tgreach/releases>. Check with `tgreach version`.
- Python 3.10+ (`uv run python` or `python3`).
- The draw.io desktop app, only for routing and PNG/SVG/PDF export (see the `drawio` skill for
  where its CLI lives on each platform). Azure icons are draw.io's azure2 library, referenced by
  URL on app.diagrams.net, so opening or exporting the file needs that host reachable. AWS and
  Google Cloud icons are draw.io's built-in shapes (`mxgraph.aws4.*`, `mxgraph.gcp3.*`), named in
  the file, not fetched by URL; the Google Cloud services without a built-in shape carry an
  embedded SVG in the file.

**Three cloud packs: Azure, AWS and Google Cloud.** The pack is chosen by the resource-type
prefix (`azurerm_`, `azapi_`, `azuread_`, `azuredevops_` for Azure; `aws_`; `google_`), and by the module
source for units that were not read. **One cloud per diagram.** An estate that mixes clouds
is refused with the count per cloud (`aws (12), gcp (3)`); pick one with `--cloud` and the other
cloud's resources are left out and listed, never drawn with the wrong bands. Say so rather than
choosing silently. A provider with no pack (`oci_`, say) is refused with its name; `random`,
`tls` and the like do not count as a cloud.

## Run it

Call the helper by its absolute path. It sits in `scripts/` next to this file; your agent
gives the skill's base directory when the skill loads. Shell state does not carry between
tool calls, so define the function in each command block.

```bash
UV="$(command -v uv || ls "$HOME/.local/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null | head -1)"
IACD_DIR="${IACD_DIR:-$(ls -d "$HOME/.claude/skills/iac-diagram" "$HOME/.agents/skills/iac-diagram" "$HOME/.copilot/skills/iac-diagram" 2>/dev/null | head -1)}"
iacd() { if [ -n "$UV" ]; then "$UV" run python "$IACD_DIR/scripts/diagram.py" "$@"; else python3 "$IACD_DIR/scripts/diagram.py" "$@"; fi; }

tgreach graph --live live --json > graph.json         # a Terragrunt tree; --root DIR for one root module
iacd graph.json -o architecture.drawio --title "Contoso landing zone"
```

| flag | meaning |
|---|---|
| `--level unit` | one box per Terragrunt unit; the default for a tree. What a landing-zone or deck picture wants |
| `--level resource` | resources inside a frame per unit; the default for a single root module |
| `--landscape` | the bands side by side as columns, wider than tall: **use it for a slide or deck**. Without it the bands stack, for a document page |
| `--title` | the title cell (default: `Architecture`; never a directory name, which could leak a client or user name) |
| `--cloud azure\|aws\|gcp` | use this pack even when another cloud's resources are present |

Units whose module is remote (a registry or AVM source) are drawn from their `source` string
and faded. To draw their contents, give tgreach a local clone with `--source-map`, using the
key its "not read" note prints (lowercased, for example
`--source-map azure/avm-res-network-virtualnetwork/azurerm=../clones/vnet`).

Exit codes: 0 written, 1 refused (unknown schema version, no cloud or more than one, a units-only
export asked for at resource level), 2 usage.

## Read what it printed, then pass it on

`diagram.py` writes the decisions and the gaps to stderr. **Relay them; do not drop them.**

- One line per unit: the band and why (`directory 'workloads'`, `contains Azure Firewall` or
  `default`). A unit in the wrong band is fixed by its directory name or by a pack edit, never
  by moving the box by hand and calling the file generated.
- `note: not read: …`: units and files tgreach could not read. They are on the diagram, faded.
- `note: not in the <cloud> pack …`: resource types drawn as plain boxes. Each one is a pack
  gap; list them for the user.
- `not walked through …`: a shared value skipped to avoid a web of lines. Links through it
  are not drawn; say so if the user expected them.

## Export and look at it

Route the lines with draw.io's orthogonal router, then export. Do this as two steps; the
`.drawio` from `diagram.py` stays the deterministic source.

```bash
drawio -x -f xml --layout '[{"layout":"orthogonalEdge"}]' -o routed.drawio architecture.drawio
drawio -x -f png -e -b 10 -o architecture.drawio.png routed.drawio
```

`orthogonalEdge` is draw.io's libavoid router; a bare `--layout libavoid` is rejected (checked on
32.8.8). The generator marks each label under an icon as an obstacle, and each unit frame's title
is a separate text cell over the frame's head, so the router takes lines around both, not
through them.

**Do not rearrange the generated XML with a script of your own** to fit a slide: use
`--landscape`. A hand-moved file cannot be regenerated, and a line can be lost on the way. If the
layout still does not fit, say what is wrong and hand over what the generator made.

**Open the PNG and look at it before you hand it over**: labels over lines, a line through an
icon, a band nobody expected. Say what you saw. Routing reduces crossings; it does not remove
them on a dense estate, and `--level unit` is the cure for a resource diagram that is too busy.

## What the picture means

- **Bands** follow each cloud's own landing-zone guidance, cited in `packs/<cloud>.json`:
  Azure's landing zone reference architecture (governance, management, identity, connectivity,
  workload landing zones); AWS's recommended organizational units (management account,
  Security OU, Infrastructure OU, Workloads OU); Google Cloud's landing zone elements (resource
  hierarchy and policy, identity, security controls, monitoring and logging, network, workloads
  in service projects). A unit's band comes from the first directory name that names one, then
  from its highest-ranked resource, then the default.
- **Solid arrow**: an output feeds an input. The arrow points at the consumer.
- **Dashed grey**: order only (`dependencies {}`, `skip_outputs`, an unreadable unit at unit
  level; `depends_on` or `replace_triggered_by` at resource level), or a link tgreach reached
  only by widening, or any line touching a box that was not read. Never presented as data flow.
- **Plain line, no arrow**: two resources joined by glue that is not drawn: a role
  assignment, a subnet association, a diagnostic setting.
- **Faded**: not read. Classified from its source string at most.
- Hidden on purpose (listed in the pack): resource groups, associations, role assignments,
  diagnostic settings, data sources, and resources of other providers (`random`, `tls`, …).
  Their links pass through to what they connect.
- **Subnets are drawn inside their virtual network** (listed on its box), not as separate
  boxes with arrows: containment is nesting. Their links leave from the network's box.
- A value shared by many resources (a `local.tags`, an output listing every subnet) would join
  everything to everything. Such a hub is not walked through; stderr names each one skipped.

## What it will not do

- **Read state or a plan, or touch a cloud account.** It draws what the code declares, not
  what is deployed. Drift does not show.
- **Parse HCL.** Anything the diagram needs that the graph does not carry is a request to
  tgreach.
- **Guess an icon.** Every icon in a pack was looked up in draw.io's library and probed;
  an unknown type gets a plain box with its type name, never a lookalike icon. Google Cloud
  has two sources: 11 of its 36 services use draw.io's named `mxgraph.gcp3.*` product shapes, and
  16 more (14 distinct icons) are embedded SVGs from draw.io's own `gcpicons` library, kept in
  `scripts/packs/icons/gcp-icons.json` with the pinned upstream commit and checked against it
  by the network test. The other 9 are drawn as plain boxes named for the service: 7 (Cloud
  Identity group, Organization policy, VPC peering, Secret Manager, Service account, Subnetwork,
  VPC Service Controls) have no matching icon in either library, and Folder and Project are
  plain by choice, because the only candidate, the Cloud Resource Manager icon, misreads as a
  person.
- **Draw uncertainty as fact.** Unreadable units, opaque modules and widened links are faded
  or dashed, and listed under the diagram.

Before adding a service or questioning a band, read the cloud's reference: `references/azure.md`,
`references/aws.md` or `references/gcp.md` give each band's source, each service's band and how
well the documentation supports it, and what the documentation does not settle.

Adding a service or a cloud is a pack edit: `scripts/packs/<cloud>.json`, then
`IACDIAGRAM_NETWORK=1 python3 -m unittest discover -s tests` from `scripts/` to probe every
icon (with a made-up one as the negative control): Azure icon URLs are fetched; AWS and Google
Cloud shape names must appear, with their colour, in draw.io's own shape index. Find a name with
the `drawio` plugin's `find-shapes.js "aws4 <service>"`, never from memory.
