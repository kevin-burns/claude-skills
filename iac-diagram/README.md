# iac-diagram

An editable draw.io architecture diagram of a Terraform, OpenTofu or Terragrunt codebase,
drawn from the code itself. No state, no plan, no cloud credentials.

![A Contoso landing zone drawn at unit level: governance, management, connectivity and workload bands, with arrows where one unit's output feeds another's input](images/example-unit.webp)

*The fixture estate in `scripts/tests/fixtures/azure-lz`, at unit level. The DNS unit uses a
remote AVM module, so it is faded and classified from its source string. The dashed lines are
order-only dependencies.*

## Why

Architects draw landing zones by hand in draw.io, and the picture drifts from the code on the
first change. Tools that draw from a plan or from state need credentials and show what is
deployed, not what is designed. `terraform graph` shows every variable and local, which is
unreadable as an architecture picture.

This skill draws from the HCL, through [tgreach](https://github.com/kevin-burns/tgreach),
which already builds the dependency graph across Terragrunt units and follows each output to
the inputs that read it. The skill only decides how the graph looks.

## How it works

```
tgreach graph --json   (Go, separate repo: the facts)
        |
read      graph JSON -> plain model                      the only code that knows the JSON
classify  resource type / module source -> service, band  data-driven: packs/<cloud>.json
select    what is worth drawing; glue passed through
layout    bands -> coordinates
emit      -> draw.io XML                                 the only code that knows draw.io
        |
draw.io CLI: orthogonal routing, PNG/SVG/PDF export
```

- **Cloud knowledge is data.** `scripts/packs/azure.json`, `aws.json` and `gcp.json` map resource
  types and module names to a service, an icon and a band. The pack is picked by the resource-type
  prefix (`azurerm_`/`azapi_`, `aws_`, `google_`). A new service or a new cloud is a pack edit plus
  its tests.
- **Icons are looked up, never guessed.** Azure icons are draw.io's azure2 library, each URL probed
  by a network test. AWS and Google Cloud icons are draw.io's built-in shapes (`mxgraph.aws4.*`,
  `mxgraph.gcp3.*`); the network test checks every shape name and colour against draw.io's own
  shape index. Google Cloud services with no built-in shape use SVGs embedded from draw.io's own
  `gcpicons` library (jgraph/drawio, Apache-2.0 code, Google's artwork), and the network test checks each
  against the pinned upstream file. Each test has a made-up name as the negative control. A service with no icon in
  draw.io's library is drawn as a plain box named for the service.
- **Bands** follow each cloud's own guidance, cited in its pack:
  Microsoft's
  [Azure landing zone reference architecture](https://learn.microsoft.com/azure/cloud-adoption-framework/ready/landing-zone/);
  AWS's [foundational organizational units](https://docs.aws.amazon.com/whitepapers/latest/organizing-your-aws-environment/foundational-ous.html)
  and Security Reference Architecture (Management account, Security, Infrastructure, Workloads); Google's
  [landing zone design](https://cloud.google.com/architecture/landing-zones) (resource hierarchy,
  identity, security controls, monitoring and logging, network, service projects).
  A unit's band comes from its directory name first (`workloads/app1/network` is a workload,
  though a virtual network alone would not say so), then from its highest-ranked resource.
  The grounding for each cloud, service by service, is in [`references/azure.md`](references/azure.md),
  [`references/aws.md`](references/aws.md) and [`references/gcp.md`](references/gcp.md).
- **Uncertainty stays visible.** Units tgreach could not read are faded. Order-only links,
  widened links and any line touching a faded box are dashed. All are listed under the diagram
  and on stderr.
- **Containment is nesting.** Subnets are listed on their virtual network's box rather than
  drawn as arrows, which was the largest source of clutter in the first render review.
- **Deterministic.** The same graph gives byte-identical XML, which is what the golden tests check.

## Use

### Install once

```bash
brew install kevin-burns/tap/tgreach   # reads the HCL; v0.2.0 or later
```

The skill itself is Python 3.10+ standard library. Install the
[draw.io desktop app](https://www.drawio.com) as well if you want routed edges and PNG, SVG or
PDF export; the `.drawio` file opens without it.

### From Claude

Ask for the picture in plain words, in the repository you want drawn:

- "Draw the architecture of this Terragrunt repo."
- "Diagram the landing zone under `live/`, resource level, landscape for a slide."
- "Visualise what this Terraform root deploys."

Claude runs the steps below and reports what it could not read. A flowchart, or a diagram of a
system described in words rather than read from code, is the `drawio` or `excalidraw-diagram`
skill.

### From the command line

A Terragrunt tree:

```bash
tgreach graph --live live --json > graph.json
python3 scripts/diagram.py graph.json -o architecture.drawio --title "Contoso landing zone"
drawio -x -f xml --layout '[{"layout":"orthogonalEdge"}]' -o routed.drawio architecture.drawio
drawio -x -f png -e -b 10 -o architecture.drawio.png routed.drawio
```

A single Terraform or OpenTofu root module, with no Terragrunt:

```bash
tgreach graph --root path/to/root --json > graph.json
python3 scripts/diagram.py graph.json -o architecture.drawio --level resource
```

| Option | What it does |
|---|---|
| `--level unit` / `resource` | one box per Terragrunt unit (the default for a tree), or the resources inside each unit |
| `--landscape` | bands side by side as columns, for a slide; stacked rows otherwise, for a document |
| `--title` | the diagram title |
| `--cloud azure` / `aws` / `gcp` | which cloud to draw when the code mixes clouds; without it a mixed estate is refused with the count per cloud |
| `tgreach graph --source-map REPO=DIR` | read a remote module from a local clone, so its resources are drawn instead of faded |

The cloud is picked from the resource types (`azurerm_`/`azapi_`, `aws_`, `google_`). The
meaning of every line style and the stated boundaries are in [SKILL.md](SKILL.md).

## Requirements

- [tgreach](https://github.com/kevin-burns/tgreach) v0.2.0 or later (`brew install kevin-burns/tap/tgreach`)
- Python 3.10+, standard library only
- [draw.io desktop](https://www.drawio.com) for routing and export. Icons are referenced by URL on
  app.diagrams.net, so opening the file needs that host reachable

## Limits

- **One cloud per diagram.** An estate that mixes clouds is refused with the count per cloud;
  `--cloud` draws one and lists what it left out.
- **Nine Google Cloud services have no icon.** Of the pack's 36 Google Cloud services, 11 use
  draw.io's `mxgraph.gcp3.*` shapes and 16 use embedded SVGs from draw.io's `gcpicons` library
  (the file is larger for it); the other 9 are plain boxes. Seven (Cloud Identity group,
  Organization policy, VPC peering, Secret Manager, Service account, Subnetwork, VPC Service
  Controls) have no matching icon; Folder and Project are plain by choice, because the Cloud
  Resource Manager icon reads as a person. AWS and
  Google Cloud packs cover common resource types, not the whole provider: a type not in the pack
  is drawn as a plain box and listed.
- **Band placement follows the cited guidance only where it names the resource.** The rest is
  judgement and is marked as such in the cloud's reference file (`references/`): for example
  Azure public IPs, NAT gateways and per-subscription alert tooling; AWS IAM, CloudWatch,
  EventBridge and Backup; GCP service accounts, Workload Identity pools, Artifact Registry and
  Apigee. Most workload services rest only on the generic statement that workloads live in the
  workload subscription, account or project. Google's bootstrap stage has no band.
- What is deployed, drift, and links made by name lookups or external code do not show:
  tgreach does not model them, so nothing here can draw them.
- Inside a remote module nothing is visible unless tgreach is given a local clone with
  `--source-map`.

## Tests

```bash
cd scripts && python3 -m unittest discover -s tests
IACDIAGRAM_NETWORK=1 python3 -m unittest discover -s tests   # also probe every icon URL
```

The three fixture estates (`scripts/tests/fixtures/azure-lz`, `aws-lz`, `gcp-lz`) were written for
these tests. Their graph JSON is committed, so the suite runs without tgreach. When tgreach is
installed, one test re-exports each graph and checks it is still current.

## Credit

Thomas Thornton's
[Azure Diagram Agent Skill with Draw.io MCP](https://thomasthornton.cloud/azure-diagram-agent-skill-with-draw-io-mcp/)
seeded several ideas: check that every icon resolves, keep the bands few, and apply
cloud-specific rules only when that cloud is present. No code was taken from it. That repository
has no licence, so it was read for ideas only.

MIT.
