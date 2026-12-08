#!/usr/bin/env python3
"""Measure the markdown parser against the provider's real schema (`tofu providers schema`).

The other check, live_check.py, counts field NAMES. It cannot see a field returned in the
wrong block, an enum value returned as a field, or a lost Required flag, which is exactly
what two black-box tests found it missing. This one compares every parsed field with the
schema, so it can.

    python3 scripts/schema_check.py dev         # the resources the parser was tuned on
    python3 scripts/schema_check.py holdout     # never tuned on: the honest number
    python3 scripts/schema_check.py -v linode/linode resources instance

Per resource. Every field the parser RETURNED is judged on the location it claims:
  placed    the schema has that name at that block path (or the doc names a suffix of it)
  misplaced the schema has the name, but not at the claimed block
  invented  the schema has no field of that name anywhere (an enum value, prose)
  req-wrong the doc's Required/Optional disagrees with the schema. Reported separately:
            the parser quotes the doc, so this measures the docs, not the parser
And every schema field whose name the parser returned nowhere:
  missed    the name appears in the markdown, so the parser dropped it
  doc-gap   the name never appears in the markdown: the doc omits it, not a parser miss
  flagged   misplaced, but the field is marked placement 'uncertain' (the tool warns)
  silent    misplaced-and-unflagged + invented + missed-without-an-`unparsed`-line: false
            or lost claims the tool made without saying so. The number to drive to zero.
Needs the tofu CLI and the network. Downloads provider binaries into a temporary plugin
cache (hundreds of MB for the big clouds), all removed at the end.
"""
from __future__ import annotations

import importlib.util
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("tofu_registry", HERE.parent / "tofu_registry.py")
tr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tr)

# Every resource either black-box test (2026-12-08) reported, plus the first corpus. The
# parser may be tuned against these.
DEV = [
    ("linode/linode", "resources", "linode_instance"),
    ("scaleway/scaleway", "resources", "scaleway_instance_server"),
    ("hetznercloud/hcloud", "resources", "hcloud_server"),
    ("hetznercloud/hcloud", "resources", "hcloud_load_balancer"),
    ("pagerduty/pagerduty", "resources", "pagerduty_service"),
    ("hashicorp/nomad", "resources", "nomad_csi_volume"),
    ("hashicorp/nomad", "resources", "nomad_job"),
    ("f5networks/bigip", "resources", "bigip_ltm_virtual_server"),
    ("rancher/rancher2", "resources", "rancher2_cluster_v2"),
    ("mongodb/mongodbatlas", "resources", "mongodbatlas_advanced_cluster"),
    ("hashicorp/google", "resources", "google_container_cluster"),
    ("hashicorp/aws", "resources", "aws_instance"),
    ("hashicorp/azurerm", "resources", "azurerm_storage_account"),
    ("oracle/oci", "resources", "oci_core_instance"),
    ("ibm-cloud/ibm", "resources", "ibm_is_instance"),
    ("newrelic/newrelic", "resources", "newrelic_one_dashboard"),
    ("hashicorp/vsphere", "resources", "vsphere_virtual_machine"),
    ("telmate/proxmox", "resources", "proxmox_vm_qemu", "v2.9.14"),
    # added 2026-12-08 from the third black-box test, which found these badly placed
    ("integrations/github", "resources", "github_repository_ruleset"),
    ("integrations/github", "resources", "github_organization_ruleset"),
    ("linode/linode", "resources", "linode_firewall"),
    ("linode/linode", "resources", "linode_lke_cluster"),
    ("linode/linode", "resources", "linode_nodebalancer"),
    ("linode/linode", "resources", "linode_object_storage_bucket"),
    ("hetznercloud/hcloud", "resources", "hcloud_load_balancer_service"),
]

# Chosen 2026-12-08 BEFORE any tuning against them, and not looked at during tuning.
# Run it last; if the parser is then changed because of it, these stop being a holdout
# and the next round needs new ones.
HOLDOUT = [
    ("gitlabhq/gitlab", "resources", "gitlab_project"),
    ("microsoft/azuredevops", "resources", "azuredevops_build_definition"),
    ("integrations/github", "resources", "github_repository"),
    ("hashicorp/aws", "resources", "aws_lb_listener"),
    ("hashicorp/azurerm", "resources", "azurerm_application_gateway"),
    ("hashicorp/google", "resources", "google_compute_instance"),
    ("vultr/vultr", "resources", "vultr_instance"),
    ("equinix/equinix", "resources", "equinix_metal_device"),
    ("opsgenie/opsgenie", "resources", "opsgenie_team"),
    ("ovh/ovh", "resources", "ovh_cloud_project_kube"),
    ("launchdarkly/launchdarkly", "resources", "launchdarkly_feature_flag"),
    ("sumologic/sumologic", "resources", "sumologic_collector"),
    ("ns1-terraform/ns1", "resources", "ns1_record"),
    ("hashicorp/kubernetes", "resources", "kubernetes_ingress_v1"),
    ("hashicorp/vault", "resources", "vault_database_secret_backend_connection"),
    ("cloudflare/cloudflare", "resources", "cloudflare_zero_trust_access_application"),
    ("spotinst/spotinst", "resources", "spotinst_ocean_aws"),
    ("tencentcloudstack/tencentcloud", "resources", "tencentcloud_instance"),
    ("yandex-cloud/yandex", "resources", "yandex_compute_instance"),
    ("akamai/akamai", "resources", "akamai_property"),
]


def _block_ok(doc_block: str | None, schema_block: str | None) -> bool:
    if not schema_block:
        return not doc_block
    if not doc_block:
        return False
    d, s = doc_block.split("."), schema_block.split(".")
    return s[-len(d):] == d  # docs often name only the innermost block(s)


def compare(md: str, schema_block: dict) -> dict:
    """Judge every field the PARSER RETURNED against the schema (is its claimed location
    true?), and every schema field the markdown mentions (did the parser return it?)."""
    doc = tr.parse_resource_doc(md)
    sch = tr.schema_fields(schema_block)
    sch_all = sch["arguments"] + sch["attributes"]
    where: dict = {}
    for f in sch_all:
        where.setdefault(f["name"], []).append(f)
    md_tokens = set(re.findall(r"`([^`]+)`", md)) | set(re.findall(r"\*\*([^*]+)\*\*", md))
    unparsed_text = " ".join(u["text"] for u in doc["unparsed"])
    r = {"placed": [], "misplaced": [], "doc-gap": [], "missed": [], "invented": [],
         "req-wrong": [], "silent": [], "flagged": [], "overflagged": [], "req-checked": 0}
    returned = set()
    beta_names = {d["name"] for d in doc["arguments"] + doc["attributes"]
                  if "beta" in (d.get("flags") or "").lower()}
    for sec in ("arguments", "attributes"):
        for d in doc[sec]:
            label = f"{d['block'] + '.' if d['block'] else ''}{d['name']}"
            cands = where.get(d["name"], [])
            match = next((c for c in cands if _block_ok(d["block"], c["block"])), None)
            if d["block"] == "timeouts" and not cands:
                continue  # SDK timeouts are not in every schema
            if match and d.get("placement") == "uncertain":
                r["overflagged"].append(label)  # right, but the tool said it may not be
            if match:
                r["placed"].append(label)
                returned.add((match["block"], d["name"]))
                if sec == "arguments" and d.get("required") is not None and "required" in match:
                    r["req-checked"] += 1
                    if d["required"] != match["required"]:
                        r["req-wrong"].append(f"{label} doc={d['required']} "
                                              f"schema={match['required']}")
            elif cands:
                r["misplaced"].append(f"{label} (schema: "
                                      + ", ".join(c["block"] or "top" for c in cands[:3]) + ")")
                if d.get("placement") == "uncertain":
                    r["flagged"].append(label)  # wrong, but the tool says it may be
                else:
                    r["silent"].append("misplaced " + label)
            elif "beta" in (d.get("flags") or "").lower() or (d["block"] and any(
                    seg in beta_names for seg in d["block"].split("."))):
                r["placed"].append(label)  # documented as beta-only; not in the GA schema
            else:
                r["invented"].append(label)
                r["silent"].append("invented " + label)
    returned_names = {n for _, n in returned} | {d["name"] for d in doc["arguments"] + doc["attributes"]}
    for f in sch_all:
        if f["name"] in returned_names:
            continue
        label = f"{f['block'] + '.' if f['block'] else ''}{f['name']}"
        if f["name"] in md_tokens:
            r["missed"].append(label)
            if f"`{f['name']}`" not in unparsed_text:
                r["silent"].append("missed " + label)
        else:
            r["doc-gap"].append(label)
    return r


def run(targets, verbose: bool) -> int:
    worst = 0
    totals = dict.fromkeys(("silent", "req-wrong", "placed", "flagged", "overflagged",
                            "req-checked"), 0)
    with tempfile.TemporaryDirectory(prefix="schema-check-") as tmp:
        cache = Path(tmp)
        f = tr.Fetcher(cache / "docs", offline=False, refresh=False, max_age_h=24)
        print(f"{'resource':<52} {'placed':>6} {'misplc':>6} {'missed':>6} {'invent':>6} "
              f"{'req!':>4} {'silent':>6} {'flagd':>5} {'docgap':>6}")
        for t in targets:
            provider, kind, resource = t[:3]
            try:
                version = t[3] if len(t) > 3 else tr.latest_version(
                    f.get(f"providers/{provider}/index.json", moving=True)[0].get("versions") or [])
                name = tr.doc_name(f, provider, version, kind, resource)
                md = f.get(f"providers/{provider}/{version}/{kind}/{name}.md",
                           moving=False, as_json=False)[0]
                entry, _ = tr.provider_schema(provider, version, cache, offline=False)
                key = "resource_schemas" if kind == "resources" else "data_source_schemas"
                block = (entry.get(key) or {})[resource]["block"]
            except (tr.RegistryError, KeyError) as e:
                print(f"{provider}/{resource}: ERROR {type(e).__name__}: {str(e)[:150]}")
                worst += 1
                continue
            r = compare(md, block)
            print(f"{provider + ' ' + resource + ' ' + version:<52} {len(r['placed']):>6} "
                  f"{len(r['misplaced']):>6} {len(r['missed']):>6} {len(r['invented']):>6} "
                  f"{len(r['req-wrong']):>4} {len(r['silent']):>6} {len(r['flagged']):>5} "
                  f"{len(r['doc-gap']):>6}")
            worst += len(r["silent"])
            totals["silent"] += len(r["silent"])
            totals["req-wrong"] += len(r["req-wrong"])
            totals["placed"] += len(r["placed"])
            totals["flagged"] += len(r["flagged"])
            totals["overflagged"] += len(r["overflagged"])
            totals["req-checked"] += r["req-checked"]
            if verbose:
                for k in ("misplaced", "missed", "invented", "req-wrong", "overflagged"):
                    for x in r[k][:25]:
                        print(f"      {k}: {x}")
    print(f"PARSER: {totals['placed']} fields placed, {totals['silent']} silent defects, "
          f"{totals['flagged']} misplaced but flagged uncertain, "
          f"{totals['overflagged']} placed correctly but flagged uncertain")
    print(f"DOCS:   {totals['req-wrong']} of {totals['req-checked']} Required/Optional flags in "
          "the docs disagree with the schema (the parser reported the doc correctly)")
    return 0 if worst == 0 else 1


def main(argv: list[str]) -> int:
    verbose = "-v" in argv
    rest = [a for a in argv if a != "-v"]
    if rest == ["dev"]:
        return run(DEV, verbose)
    if rest == ["holdout"]:
        return run(HOLDOUT, verbose)
    if len(rest) in (3, 4):
        return run([tuple(rest)], verbose)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
