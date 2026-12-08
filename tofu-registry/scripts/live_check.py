#!/usr/bin/env python3
"""Live parser check: fetch real provider docs and count the fields the parser missed.

Not part of CI (it needs the network, and the docs change under us). Run it after any
parser change, and when a provider is reported as parsing badly:

    python3 scripts/live_check.py            # the standing corpus below
    python3 scripts/live_check.py -v         # also print each missed line
    python3 scripts/live_check.py oracle/oci resources core_instance

A "bullet" is any backticked list item in a section that can hold fields (everything
except Example, Import and similar). Enum values (quoted or ALL-CAPS) are not counted.
"missed" are bullets that did not come back as a field; "unparsed" are lines the parser
itself flagged. Neither number checks block attribution or required flags: read a sample.
Docs are fetched to a temporary cache and never written into this repository.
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

# Chosen to cover every doc style seen so far, including the ones that once parsed badly.
CORPUS = [
    ("hashicorp/aws", "resources", "vpc"), ("hashicorp/aws", "resources", "instance"),
    ("hashicorp/aws", "datasources", "iam_policy_document"),
    ("hashicorp/azurerm", "resources", "storage_account"),
    ("hashicorp/azurerm", "resources", "kubernetes_cluster"),
    ("hashicorp/google", "resources", "container_cluster"),
    ("hashicorp/google", "resources", "storage_bucket"),
    ("hashicorp/kubernetes", "resources", "deployment_v1"),
    ("hashicorp/helm", "resources", "release"), ("hashicorp/vault", "resources", "kv_secret_v2"),
    ("hashicorp/vsphere", "resources", "virtual_machine"),
    ("oracle/oci", "resources", "core_instance"), ("oracle/oci", "datasources", "core_instances"),
    ("ibm-cloud/ibm", "resources", "is_instance"),
    ("digitalocean/digitalocean", "resources", "droplet"),
    ("newrelic/newrelic", "resources", "one_dashboard"),
    ("cloudflare/cloudflare", "resources", "dns_record"), ("datadog/datadog", "resources", "monitor"),
    ("integrations/github", "resources", "branch_protection"),
    ("kreuzwerker/docker", "resources", "container"), ("okta/okta", "resources", "app_oauth"),
    ("aliyun/alicloud", "resources", "instance"),
]


def bullets(md: str) -> list[tuple[int, str, str]]:
    kind, fence, out = None, False, []
    for i, line in enumerate(md.splitlines(), 1):
        if re.match(r"^\s*(```|~~~)", line):
            fence = not fence
            continue
        if fence:
            continue
        h = re.match(r"^##\s+(.*)", line)
        if h and not line.startswith("###"):
            kind = tr._section_kind(h.group(1))
            continue
        m = re.match(r"^\s*[*+-]\s+`([^`]+)`", line)
        if m and kind not in (None, "skip") and not tr._ENUM_VALUE.fullmatch(m.group(1)):
            out.append((i, tr._split_path(m.group(1))[1], line.strip()[:120]))  # leaf name
    return out


def check(f, provider: str, kind: str, name: str, verbose: bool) -> int:
    idx, _ = f.get(f"providers/{provider}/index.json", moving=True)
    version = tr.latest_version(idx.get("versions") or [])
    md, _ = f.get(f"providers/{provider}/{version}/{kind}/{name}.md", moving=False, as_json=False)
    doc = tr.parse_resource_doc(md)
    got = {x["name"] for x in doc["arguments"] + doc["attributes"]}
    cands = bullets(md)
    missed = [c for c in cands if c[1] not in got]
    print(f"{provider:<26} {kind[:4]} {name:<22} {version:<9} fields {len(got):>4}  "
          f"bullets {len(cands):>4}  missed {len(missed):>3}  unparsed {len(doc['unparsed']):>3}")
    if verbose:
        for c in missed:
            print(f"      missed line {c[0]}: {c[2]}")
        for u in doc["unparsed"]:
            print(f"      unparsed line {u['line']}: {u['text']}")
    return len(missed)


def main(argv: list[str]) -> int:
    verbose = "-v" in argv
    rest = [a for a in argv if a != "-v"]
    targets = [tuple(rest[:3])] if len(rest) == 3 else CORPUS
    total = 0
    with tempfile.TemporaryDirectory() as cache:
        f = tr.Fetcher(Path(cache), offline=False, refresh=False, max_age_h=24)
        for t in targets:
            try:
                total += check(f, *t, verbose)
            except tr.RegistryError as e:
                print(f"{'/'.join(t)}: ERROR {e}")
                total += 1
    print(f"total missed: {total}")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
