# Google Cloud pack: where each service sits and why

Grounding for `scripts/packs/gcp.json`. Checked 2026-12-17 against Google's landing-zone pages, the enterprise foundations blueprint and the terraform-example-foundation README. Read this before adding a service or questioning a placement. It is a reference, not a copy of the vendor pages: one short quote per service at most, and many services carry none.

## Bands

Sources: [landing zones](https://cloud.google.com/architecture/landing-zones), [resource hierarchy](https://cloud.google.com/architecture/landing-zones/decide-resource-hierarchy), [network design](https://cloud.google.com/architecture/landing-zones/decide-network-design), [security](https://cloud.google.com/architecture/landing-zones/decide-security), [blueprint organization structure](https://cloud.google.com/architecture/blueprints/security-foundations/organization-structure), [blueprint networking](https://cloud.google.com/architecture/blueprints/security-foundations/networking), [terraform-example-foundation](https://github.com/terraform-google-modules/terraform-example-foundation).

| Band (internal name) | Stands for |
|---|---|
| Resource hierarchy and policy (`governance`) | organization, folders, organization policy |
| Identity (`identity`) | Cloud Identity, IAM |
| Security controls (`security`) | KMS, Security Command Center, VPC Service Controls, central secrets |
| Monitoring and logging (`management`) | log sinks, Cloud Monitoring |
| Network (`connectivity`) | Shared VPC host project: VPC, subnets, firewall, Cloud Router and NAT, peering, VPN, Interconnect, DNS |
| Workloads (service projects) (`workloads`) | service projects that host application resources; also the default band |

The bands match Google's landing-zone elements, not its folder or stage layout. Google says there is "no single or standard implementation of a landing zone", and one blueprint folder (common) holds the logging, SCC, KMS and secrets projects, which span this pack's security and management bands.

## Decisions by the pack owner

- **No bootstrap band.** The example foundation's 0-bootstrap stage (seed project, CI/CD project, state bucket, pipeline service accounts) has no band; a unit like that takes its band from its directory (`bootstrap` is a governance keyword) or the default.
- **Six moves applied from the research**: `secret_manager` to security; `vpc_network`, `subnetwork`, `firewall`, `cloud_router` (including NAT) and `peering` to connectivity.
- Exceptions Google documents (peering and floating projects that own a VPC in a service project; per-workload Secret Manager) are resolved by the unit's directory, not by the service default.
- **Icons.** 11 services use draw.io's `mxgraph.gcp3.*` stencils; 16 use SVGs embedded from draw.io's `gcpicons` library (`scripts/packs/icons/gcp-icons.json`). Nine are plain boxes: seven have no matching icon, and Folder and Project are plain by choice (the Cloud Resource Manager icon reads as a person). The stencil is kept wherever both exist: it is the current Google style and the older library images do not render better.

## Services

Verdict: **documented** (a page names the resource or its placement), **documented, generic** (only a generic or weak statement), **depends** (the band follows the owning account, project or subscription), **judgement** (no page found).

| Service (key) | Band in the pack | Verdict | Quote | URL(s) |
|---|---|---|---|---|
| AlloyDB (`alloydb`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Apigee (`apigee`) | none: directory or neighbour decides, default Workloads (service projects) | judgement |  |  |
| Artifact Registry (`artifact_registry`) | none: directory or neighbour decides, default Workloads (service projects) | judgement |  |  |
| BigQuery (`bigquery`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Cloud Functions (`cloud_functions`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Cloud Identity group (`cloud_identity_group`) | Identity | documented | “A Cloud Identity account synchronizes with an on-premises identity provider and Identity and Access Management (IAM) providing granular access to Google Cloud resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Cloud Router / NAT (`cloud_router`) | Network | documented | “Each Shared VPC network has four Cloud Routers, two in each region, with the dynamic routing mode set to global” | <https://cloud.google.com/architecture/blueprints/security-foundations/networking> |
| Cloud Run (`cloud_run`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Cloud SQL (`cloud_sql`) | none: directory or neighbour decides, default Workloads (service projects) | documented | “Private service networking configured to enable workload dependant resources like Cloud SQL.” | <https://github.com/terraform-google-modules/terraform-example-foundation> |
| Cloud Storage bucket (`cloud_storage`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Compute Engine (`compute_engine`) | none: directory or neighbour decides, default Workloads (service projects) | documented | “deploy a simple Compute Engine instance in one of the business unit projects” | <https://github.com/terraform-google-modules/terraform-example-foundation> |
| Cloud DNS (`dns`) | Network | documented | “A Cloud DNS private zone hosts DNS records for your deployments in Google Cloud.” | <https://cloud.google.com/architecture/landing-zones> |
| VPC firewall (`firewall`) | Network | documented | “Virtual Private Cloud (VPC) firewall rules control connectivity to and from workloads in the Shared VPC networks.” | <https://cloud.google.com/architecture/landing-zones> |
| Folder (`folder`) | Resource hierarchy and policy | documented | “The resource hierarchy consists of folders, projects, and resources, and it defines the structure and use of Google Cloud services within an organization.” | <https://cloud.google.com/architecture/blueprints/security-foundations/organization-structure> |
| GKE cluster (`gke`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| GKE node pool (`gke_node_pool`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Custom IAM role (`iam_custom_role`) | Identity | documented | “A Cloud Identity account synchronizes with an on-premises identity provider and Identity and Access Management (IAM) providing granular access to Google Cloud resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Cloud Interconnect (`interconnect`) | Network | documented | “Cloud Interconnect connects on-premises applications and users.” | <https://cloud.google.com/architecture/landing-zones> |
| Cloud KMS key (`kms`) | Security controls | documented | “Centralized projects are created for a team responsible for managing and auditing encryption keys to help meet compliance requirements.” | <https://cloud.google.com/architecture/security-foundations> |
| Cloud Load Balancing (`load_balancer`) | none: directory or neighbour decides, default Workloads (service projects) | documented | “For workloads that require inbound traffic from the internet, we recommend that you design your workload with Cloud Load Balancing and Google Cloud Armor” | <https://cloud.google.com/architecture/blueprints/security-foundations/networking> |
| Log sink (`log_sink`) | Monitoring and logging | documented | “Log sinks are configured at the organization node to aggregate logs from all projects in the resource hierarchy.” | <https://cloud.google.com/architecture/blueprints/security-foundations/detective-controls> |
| Cloud Monitoring (`monitoring`) | Monitoring and logging | documented | “Google Cloud Observability includes Cloud Monitoring for monitoring and Cloud Logging for logging.” | <https://cloud.google.com/architecture/landing-zones> |
| Organization policy (`org_policy`) | Resource hierarchy and policy | documented | “The blueprint enforces policies at the organization node so that these controls are inherited by all folders and projects within the organization.” | <https://cloud.google.com/architecture/blueprints/security-foundations/preventative-controls> |
| VPC peering (`peering`) | Network | documented | “each of the development, non-production, and production networks (spokes) are connected to the hub network through VPC Network Peering.” | <https://cloud.google.com/architecture/blueprints/security-foundations/networking> |
| Project (`project`) | none: directory or neighbour decides, default Workloads (service projects) | documented | “This step is focused on creating service projects with a standard configuration that are attached to the Shared VPC created in the previous step” | <https://github.com/terraform-google-modules/terraform-example-foundation> |
| Pub/Sub (`pubsub`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Security Command Center (`scc`) | Security controls | documented | “Threat detection and monitoring capabilities are provided using a combination of built-in security controls from Security Command Center and custom solutions” | <https://cloud.google.com/architecture/blueprints/security-foundations/detective-controls> |
| Secret Manager (`secret_manager`) | Security controls | documented | “Centralized projects are created for a team responsible for managing and auditing the use of sensitive application secrets to help meet compliance requirements.” | <https://cloud.google.com/architecture/security-foundations> |
| Service account (`service_account`) | none: directory or neighbour decides, default Workloads (service projects) | judgement |  |  |
| Shared VPC (`shared_vpc`) | Network | documented | “Network topologies use Shared VPC to provide network resources for workloads across multiple regions and zones, separated by environment, and managed centrally.” | <https://cloud.google.com/architecture/security-foundations> |
| Spanner (`spanner`) | none: directory or neighbour decides, default Workloads (service projects) | documented, generic | “These service projects host your application resources.” | <https://cloud.google.com/architecture/landing-zones> |
| Subnetwork (`subnetwork`) | Network | documented | “Each Shared VPC network has two subnets, with each subnet in a different region.” | <https://cloud.google.com/architecture/blueprints/security-foundations/networking> |
| VPC network (`vpc_network`) | Network | documented | “Network administrators manage network resources in a centralized host project” | <https://cloud.google.com/architecture/blueprints/security-foundations/networking> |
| VPC Service Controls (`vpc_sc`) | Security controls | documented | “VPC Service Controls defines a perimeter around sensitive resources that helps to restrict access from outside the perimeter.” | <https://cloud.google.com/architecture/landing-zones/decide-security> |
| Cloud VPN (`vpn`) | Network | documented | “All the network designs discussed in this document provide access from on-premises to cloud environments through Cloud VPN or Cloud Interconnect.” | <https://cloud.google.com/architecture/landing-zones/decide-network-design> |
| Workload identity pool (`workload_identity`) | Identity | judgement |  |  |

## What the documentation does not settle

- `workload_identity` (identity or security are both defensible), `service_account` (follows the project that owns it), `artifact_registry` (workloads unless it is the CI/CD project) and `apigee` (workloads, or its own platform project) have no documented placement (judgement).
- 12 of the research's 26 "keep" placements rest only on the generic sentence that service projects host application resources, or on a weak topical link.
- BigQuery, Cloud Storage and Pub/Sub also appear in foundation projects (logging, seed, SCC); check the owning project.
- Logging sits twice in Google's text: its own element in the overview, and a security decision in decide-security. Management follows the overview.
- The foundation also has stages (0-bootstrap, 1-org, 2-environments, 3-networks, 4-projects, 5-app-infra) that do not map one-to-one to bands.
