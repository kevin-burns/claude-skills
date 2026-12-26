"""Tests for iac-diagram. Standard library unittest; run from scripts/:

    python3 -m unittest discover -s tests

The fixture estates under fixtures/{azure,aws,gcp}-lz were written for these tests. Their graph
JSON is committed so the tests do not need tgreach; test_fixture_graph_is_current re-exports them
when tgreach is installed. Regenerate goldens after an intended change with
IACDIAGRAM_UPDATE_GOLDEN=1 and look at the rendered PNG before committing them.
"""

from __future__ import annotations

import base64
import contextlib
import copy
import http.client
import io
import itertools
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
import urllib.parse
import xml.parsers.expat

# Run from scripts/ (`python3 -m unittest discover -s tests`), which puts scripts/ on sys.path.
import diagram
from iacdiagram import classify, emit_drawio, layout, read, selection

HERE = pathlib.Path(__file__).resolve().parent

FIX = HERE / "fixtures"
GRAPH = FIX / "azure-lz.graph.json"
TITLE = "Contoso landing zone"
CLOUDS = ("azure", "aws", "gcp")  # each has a fixture estate: fixtures/<cloud>-lz


def load_doc() -> dict:
    return json.loads(GRAPH.read_text(encoding="utf-8"))


GCPICONS_COMMIT = "87d742c0a2dd2b730fac6a19d1896434367b6dbd"


def pack_doc(name: str) -> dict:
    return json.loads((classify.PACK_DIR / f"{name}.json").read_text())


def azure():
    return classify.load_pack("azure")


def build_diagram(level: str, cloud: str = "azure"):
    g = read.load(str(FIX / f"{cloud}-lz.graph.json"))
    build = selection.build_unit_level if level == "unit" else selection.build_resource_level
    return build(g, classify.load_pack(cloud), TITLE)


def render(level: str, across: bool = False, cloud: str = "azure") -> str:
    return emit_drawio.emit(layout.place(build_diagram(level, cloud), across=across))


def cells_of(xml_text: str) -> list[dict]:
    cells: list[dict] = []
    parser = xml.parsers.expat.ParserCreate()
    parser.StartElementHandler = lambda name, attrs: name == "mxCell" and cells.append(attrs)
    parser.Parse(xml_text, True)
    return cells


def style_map(style: str) -> dict[str, str]:
    return dict(kv.split("=", 1) for kv in style.split(";") if "=" in kv)


def index_lists(styles: list[str], icon: str, color: str) -> bool:
    """Does draw.io's shape index hold a style that draws this shape name in this color?"""
    return any(f"={icon};" in st and re.search(rf"fillColor={color}(;|$)", st) for st in styles)


def run_cli(*args: str) -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = diagram.main(list(args))
    return code, err.getvalue()


class ReadTests(unittest.TestCase):
    def test_refuses_unknown_schema(self):
        doc = load_doc()
        doc["schema_version"] = 2
        with self.assertRaisesRegex(read.GraphError, "schema_version 2"):
            read.parse(doc)

    def test_refuses_non_tgreach_json(self):
        with self.assertRaisesRegex(read.GraphError, "no schema_version"):
            read.parse({"nodes": []})

    def test_structural_widenings_do_not_make_modules_opaque(self):
        g = read.parse(load_doc())
        self.assertEqual(g.opaque_modules, set())
        self.assertEqual(set(g.unreadable), {"connectivity/dns"})

    def test_widened_only_edges_are_flagged(self):
        g = read.parse(load_doc())
        flagged = [e for e in g.edges if e.widened_only]
        self.assertTrue(flagged)
        doc = load_doc()
        widened = sum(1 for e in doc["edges"] if e["reasons"] == ["widened"])
        self.assertEqual(len(flagged), widened)


class PackTests(unittest.TestCase):
    def test_every_pack_loads_and_is_consistent(self):
        for pack in classify.all_packs():
            with self.subTest(pack=pack.name):
                self.assertIn(pack.default_band, pack.band_names)
                for svc in pack.services.values():
                    if svc.icon is None:
                        self.assertEqual(svc.style, "", svc.key)
                    elif svc.icon.startswith("image:"):
                        self.assertIn("data:image/svg+xml,", svc.style, svc.key)
                        self.assertNotIn("{", svc.style, svc.key)
                    else:
                        self.assertTrue(svc.icon.startswith(pack.icon_base), svc.key)
                        self.assertNotIn("data:", svc.icon, svc.key)
                        self.assertTrue(svc.style, svc.key)
                        self.assertNotIn("{", svc.style, svc.key)  # every template field was filled
                        if pack.icon_base.startswith("https://"):
                            self.assertTrue(svc.icon.endswith(".svg"), svc.key)
                    if svc.band:
                        self.assertIn(svc.band, pack.band_names, svc.key)
                overlap = set(pack.by_type) & pack.hidden_types
                self.assertEqual(overlap, set(), "a type is both drawn and hidden")

    def test_pack_rejects_a_type_in_two_services(self):
        doc = json.loads((classify.PACK_DIR / "azure.json").read_text())
        doc["services"]["subnet"]["types"].append("azurerm_virtual_network")
        with self.assertRaisesRegex(classify.PackError, "in two services"):
            classify.Pack(doc)

    def test_a_service_cannot_name_an_unknown_icon_form_or_omit_a_color(self):
        doc = json.loads((classify.PACK_DIR / "aws.json").read_text())
        doc["services"]["vpc"]["form"] = "nope"
        with self.assertRaisesRegex(classify.PackError, "unknown icon form nope"):
            classify.Pack(doc)
        doc = json.loads((classify.PACK_DIR / "aws.json").read_text())
        del doc["services"]["vpc"]["color"]
        with self.assertRaisesRegex(classify.PackError, "needs a color"):
            classify.Pack(doc)

    def test_stencil_packs_draw_a_shape_and_azure_draws_an_image(self):
        self.assertIn("image=https://app.diagrams.net/img/lib/azure2/", azure().services["firewall"].style)
        self.assertIn("resIcon=mxgraph.aws4.eks;fillColor=#ED7100;", classify.load_pack("aws").services["eks"].style)
        self.assertIn("shape=mxgraph.aws4.nat_gateway;", classify.load_pack("aws").services["nat_gateway"].style)
        self.assertIn("shape=mxgraph.gcp3.gke;fillColor=#4285f4;", classify.load_pack("gcp").services["gke"].style)

    def test_band_sources_are_cited(self):
        for pack in classify.all_packs():
            doc = json.loads((classify.PACK_DIR / f"{pack.name}.json").read_text())
            self.assertTrue(doc["bands_source"]["url"].startswith("https://"), pack.name)
            for url in doc["bands_source"].get("also", []):
                self.assertTrue(url.startswith("https://"), (pack.name, url))

    def test_gcp_embedded_icons_are_in_the_data_file_and_decode_to_svg(self):
        pack = classify.load_pack("gcp")
        raw = json.loads((classify.PACK_DIR / pack_doc("gcp")["image_data"]).read_text())
        self.assertEqual(raw["source"]["commit"], GCPICONS_COMMIT)
        used = {s["image"] for s in pack_doc("gcp")["services"].values() if s.get("image")}
        icons = {i["title"]: i["svg_base64"] for i in raw["icons"]}
        self.assertEqual(len(icons), len(raw["icons"]), "a title appears twice")
        self.assertEqual(set(icons), used, "the data file holds exactly the icons the pack uses")
        for title, b64 in icons.items():
            with self.subTest(title=title):
                self.assertTrue(base64.b64decode(b64, validate=True).lstrip().startswith(b"<svg"))
        drawn = [s for s in pack.services.values() if s.icon and s.icon.startswith("image:")]
        self.assertTrue(drawn)
        for svc in drawn:
            self.assertIn("shape=image;", svc.style, svc.key)
        # a service never names both a stencil and an image
        for name, s in pack_doc("gcp")["services"].items():
            self.assertFalse(s.get("image") and s["icon"], name)

    def test_pack_rejects_an_image_that_is_not_in_the_data_file(self):
        doc = pack_doc("gcp")
        doc["services"]["dns"]["image"] = "Not A Real Title"
        with self.assertRaisesRegex(classify.PackError, "not in the image data"):
            classify.Pack(doc)

    def test_pack_rejects_a_service_with_a_stencil_and_an_image(self):
        doc = pack_doc("gcp")
        doc["services"]["gke"]["image"] = "Cloud DNS"
        with self.assertRaisesRegex(classify.PackError, "both a stencil icon and an image"):
            classify.Pack(doc)

    @unittest.skipUnless(os.environ.get("IACDIAGRAM_NETWORK") == "1", "set IACDIAGRAM_NETWORK=1 to probe icons")
    def test_gcp_embedded_icons_appear_verbatim_in_the_pinned_upstream_file(self):
        data = json.loads((classify.PACK_DIR / pack_doc("gcp")["image_data"]).read_text())
        raw = {i["title"]: i["svg_base64"] for i in data["icons"]}
        src = data["source"]
        conn = http.client.HTTPSConnection("raw.githubusercontent.com", timeout=60)
        try:
            conn.request("GET", f"/jgraph/drawio/{src['commit']}/{src['path']}")
            text = conn.getresponse().read().decode("utf-8")
        finally:
            conn.close()
        upstream = re.findall(r"\b(?:n|s1) \+ '([^';]*)[^']*',\s*[^,]+,[^,]+,\s*'',\s*'([^']*)'", text)
        self.assertGreater(len(upstream), 100)
        pairs = set(upstream)
        self.assertFalse([b for b, t in upstream if t == "Not A Real Title"], "negative control")
        for title, b64 in sorted(raw.items()):
            with self.subTest(title=title):
                self.assertIn((b64, title), pairs)

    @unittest.skipUnless(os.environ.get("IACDIAGRAM_NETWORK") == "1", "set IACDIAGRAM_NETWORK=1 to probe icons")
    def test_every_icon_resolves_and_a_made_up_one_does_not(self):
        """URL packs: HEAD every icon URL. Stencil packs: every (shape name, color) pair must appear in draw.io's
        own shape index, the one behind its shape search, so no name is guessed."""
        def status(url):
            u = urllib.parse.urlsplit(url)
            conn = http.client.HTTPSConnection(u.hostname, timeout=20)
            try:
                conn.request("HEAD", u.path)
                return conn.getresponse().status
            finally:
                conn.close()

        def index_styles(url):
            u = urllib.parse.urlsplit(url)
            conn = http.client.HTTPSConnection(u.hostname, timeout=60)
            try:
                conn.request("GET", u.path)
                return [e["style"] for e in json.loads(conn.getresponse().read())]
            finally:
                conn.close()

        for pack in classify.all_packs():
            doc = json.loads((classify.PACK_DIR / f"{pack.name}.json").read_text())
            if pack.icon_base.startswith("https://"):
                self.assertEqual(status(pack.icon_base + "networking/Not_A_Real_Icon_x.svg"), 404, "negative control")
                for icon in sorted({s.icon for s in pack.services.values() if s.icon}):
                    with self.subTest(icon=icon):
                        self.assertEqual(status(icon), 200)
                continue
            styles = index_styles(doc["icon_index"])
            self.assertGreater(len(styles), 1000)

            self.assertFalse(index_lists(styles, pack.icon_base + "not_a_real_icon_x", "#4285f4"), "negative control")
            for name, svc in sorted(pack.services.items()):
                if svc.icon and not svc.icon.startswith("image:"):  # embedded images have their own test
                    with self.subTest(pack=pack.name, service=name):
                        self.assertTrue(index_lists(styles, svc.icon, doc["services"][name]["color"]), svc.icon)


class ClassifyTests(unittest.TestCase):
    def test_detects_each_cloud_from_its_resource_prefix(self):
        for cloud in CLOUDS:
            with self.subTest(cloud=cloud):
                g = read.load(str(FIX / f"{cloud}-lz.graph.json"))
                pack, votes = classify.detect_cloud(g, classify.all_packs())
                self.assertEqual(pack.name, cloud)
                self.assertEqual(set(votes), {cloud})

    def test_prefixes_map_to_one_pack_each(self):
        owner = {}
        for pack in classify.all_packs():
            for prefix in pack.providers:
                self.assertNotIn(prefix, owner, f"{prefix} is claimed by two packs")
                owner[prefix] = pack.name
        self.assertEqual({p: owner[p] for p in ("azurerm", "azapi", "aws", "google")},
                         {"azurerm": "azure", "azapi": "azure", "aws": "aws", "google": "gcp"})

    def test_providers_without_a_pack_do_not_vote(self):
        g = read.parse(synthetic([res("u1", "random_pet", "a"), res("u1", "aws_vpc", "v")], []))
        pack, votes = classify.detect_cloud(g, classify.all_packs())
        self.assertEqual((pack.name, dict(votes)), ("aws", {"aws": 1}))

    def test_shallowest_directory_wins(self):
        pack = azure()
        unit = read.Unit("workloads/app1/policy", True, None)
        self.assertEqual(classify.unit_band(unit, [], pack), ("workloads", "directory 'workloads'"))

    def test_resources_decide_when_directories_do_not(self):
        pack = azure()
        unit = read.Unit("live/hub", True, None)
        unit2 = read.Unit("live/x", True, None)
        fw, vnet = pack.services["firewall"], pack.services["virtual_network"]
        self.assertEqual(classify.unit_band(unit2, [vnet, fw], pack)[0], "connectivity")
        self.assertEqual(classify.unit_band(read.Unit("live/x", True, None), [vnet], pack),
                         ("workloads", "default"))
        self.assertEqual(classify.unit_band(unit, [], pack)[0], "connectivity")

    def test_module_source_maps_to_service(self):
        pack = azure()
        self.assertEqual(pack.service_for_source("Azure/avm-res-network-privatednszone/azurerm").key, "private_dns")
        self.assertEqual(pack.service_for_source("Azure/avm-ptn-alz-sub-vending/azure").key, "subscription")
        self.assertIsNone(pack.service_for_source("../modules/thing"))


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.g = read.parse(load_doc())
        self.pack = azure()

    def test_unit_level(self):
        d = selection.build_unit_level(self.g, self.pack, TITLE)
        self.assertEqual(len(d.nodes), 8)
        dns = next(n for n in d.nodes if n.id == "u:connectivity/dns")
        self.assertFalse(dns.certain)
        self.assertEqual(dns.service.key, "private_dns")
        hub = next(n for n in d.nodes if n.id == "u:connectivity/hub-network")
        self.assertEqual((hub.band, hub.service.key), ("connectivity", "firewall"))
        e = next(e for e in d.edges if e.dst == "u:connectivity/dns")
        self.assertTrue(e.ordering)
        self.assertFalse(e.certain)
        data = next(e for e in d.edges if e.src == "u:connectivity/hub-network" and e.dst == "u:workloads/app1/network")
        self.assertFalse(data.ordering)
        self.assertTrue(data.certain)

    def test_resource_level_hides_glue_and_keeps_its_meaning(self):
        d = selection.build_resource_level(self.g, self.pack, TITLE)
        labels = {n.label for n in d.nodes}
        self.assertNotIn("azurerm_resource_group", labels)
        self.assertFalse(any("resource_group" in n.id for n in d.nodes))
        pairs = {(e.src.split(":", 1)[1], e.dst.split(":", 1)[1], e.association) for e in d.edges}
        # A diagnostic setting joins the firewall and the workspace: an association, no arrow.
        self.assertIn(("connectivity/hub-network:azurerm_firewall.hub",
                       "management/log-analytics:azurerm_log_analytics_workspace.this", True), pairs)
        # A workspace ID passed through a unit output and a unit input: one arrow across units.
        self.assertIn(("management/log-analytics:azurerm_log_analytics_workspace.this",
                       "workloads/app1/aks:azurerm_kubernetes_cluster.this", False), pairs)

    def test_resource_level_collapses_and_disambiguates(self):
        d = selection.build_resource_level(self.g, self.pack, TITLE)
        mg = [n for n in d.nodes if n.group == "platform/management-groups"]
        self.assertEqual(len(mg), 1)
        self.assertEqual(mg[0].count, 3)
        policies = [n for n in d.nodes if n.group == "platform/policy"]
        self.assertEqual(sorted(n.note for n in policies),
                         ["management_group_policy_assignment", "policy_definition"])


def synthetic(nodes, edges, units=None, unreadable=None, widenings=None):
    """A minimal schema-1 document for probing one behaviour at a time."""
    units = units or sorted({n["unit"] for n in nodes})
    return {
        "schema_version": 1, "tgreach_version": "test", "input": "live", "level": "node",
        "units": [{"name": u, "readable": u not in (unreadable or {}), "source": "../m"} for u in units],
        "unit_dependencies": [], "nodes": nodes, "edges": edges, "widenings": widenings or [],
        "unresolved": [], "not_read": [],
        "unreadable_units": [{"unit": u, "error": e, "dependencies_known": False}
                             for u, e in (unreadable or {}).items()],
        "advisory": "",
    }


def res(unit, rtype, name, module=""):
    ref = f"{rtype}.{name}"
    return {"id": f"{unit}:{module + '.' if module else ''}{ref}", "unit": unit, "module": module, "ref": ref,
            "kind": "resource", "layer": "terraform", "type": rtype, "provider_prefix": rtype.split("_")[0]}


def var(unit, name, kind="variable", prefix="var"):
    return {"id": f"{unit}:{prefix}.{name}", "unit": unit, "module": "", "ref": f"{prefix}.{name}",
            "kind": kind, "layer": "terraform"}


def edge(a, b, *reasons):
    return {"dependency": a["id"] if isinstance(a, dict) else a, "dependent": b["id"] if isinstance(b, dict) else b,
            "reasons": list(reasons) or ["reference"]}


class ReviewFindingTests(unittest.TestCase):
    """One test per finding of the 2026-12-16 code review, each on a synthetic graph."""

    def build(self, doc):
        return selection.build_resource_level(read.parse(doc), azure(), "t")

    def test_edge_from_a_box_not_read_is_never_certain(self):
        ph = {"id": "x:unit.unreadable", "unit": "x", "module": "", "ref": "unit.unreadable", "kind": "placeholder",
              "layer": "terraform", "placeholder": "unreadable_unit"}
        vnet = res("u1", "azurerm_virtual_network", "a")
        v = var("u1", "in")
        doc = synthetic([ph, v, vnet], [edge(ph, v, "unit_input"), edge(v, vnet)], unreadable={"x": "nope"})
        d = self.build(doc)
        e = next(e for e in d.edges if e.src == "r:x:unit.unreadable")
        self.assertFalse(e.certain)

    def test_depends_on_only_is_order_not_data(self):
        vnet, kv = res("u1", "azurerm_virtual_network", "a"), res("u2", "azurerm_key_vault", "k")
        d = self.build(synthetic([vnet, kv], [edge(vnet, kv, "depends_on")]))
        self.assertEqual([(e.ordering, e.certain) for e in d.edges], [(True, True)])
        d = self.build(synthetic([vnet, kv], [edge(vnet, kv, "depends_on", "reference")]))
        self.assertEqual([(e.ordering, e.certain) for e in d.edges], [(False, True)])

    def test_module_is_opaque_only_without_source_dir(self):
        read_mod = {"id": "u1:module.net", "unit": "u1", "module": "", "ref": "module.net", "kind": "module",
                    "layer": "terraform", "source": "../m", "source_dir": "../m"}
        gone = dict(read_mod, id="u1:module.gone", ref="module.gone", source="Azure/avm-res-keyvault-vault/azurerm")
        gone.pop("source_dir")
        widen = [{"at": "u1:module.net", "why": "for_each on a module call", "reaches_nodes": 3}]
        g = read.parse(synthetic([read_mod, gone], [], widenings=widen))
        self.assertEqual(g.opaque_modules, {"u1:module.gone"})
        d = selection.build_resource_level(g, azure(), "t")
        self.assertEqual([(n.label, n.certain) for n in d.nodes], [("Key Vault", False)])

    def test_shared_hub_is_not_walked_through(self):
        n = selection.HUB_DEGREE + 2
        srcs = [res("u1", "azurerm_storage_account", f"s{i}") for i in range(n)]
        dsts = [res("u2", "azurerm_key_vault", f"k{i}") for i in range(n)]
        hub = var("u1", "tags", kind="local", prefix="local")
        doc = synthetic(srcs + dsts + [hub], [edge(s, hub) for s in srcs] + [edge(hub, t) for t in dsts])
        d = self.build(doc)
        self.assertEqual(d.edges, [])
        self.assertTrue(any("not walked through" in x and "local.tags" in x for x in d.decisions))

    def test_subnets_fold_into_their_virtual_network(self):
        d = selection.build_resource_level(read.parse(load_doc()), azure(), TITLE)
        spoke = next(n for n in d.nodes if n.id.endswith("azurerm_virtual_network.spoke"))
        self.assertEqual(spoke.note, "2 subnet(s): aks, pe")
        self.assertFalse(any(n.service and n.service.key == "subnet" for n in d.nodes))
        pairs = {(e.src.split(".")[-1], e.dst.split(".")[-1]) for e in d.edges}
        self.assertIn(("spoke", "this"), pairs)  # the AKS subnet's link now leaves the spoke network

    def test_node_pool_is_not_a_second_cluster(self):
        self.assertEqual(azure().service_for_type("azurerm_kubernetes_cluster_node_pool").label, "AKS node pool")

    def test_unknown_dependencies_are_noted(self):
        kv = res("u1", "azurerm_key_vault", "k")
        doc = synthetic([kv], [], units=["u1", "x"], unreadable={"x": "nope"})
        d = self.build(doc)
        self.assertIn("x: what it depends on is unknown, so it may have inputs not drawn", d.notes)

    def test_incomplete_document_is_refused_not_a_traceback(self):
        doc = load_doc()
        del doc["units"][0]["readable"]
        with self.assertRaisesRegex(read.GraphError, "not a complete tgreach graph document"):
            read.parse(doc)
        doc = load_doc()
        del doc["nodes"]
        with self.assertRaisesRegex(read.GraphError, "level is node but nodes or edges are absent"):
            read.parse(doc)

    def test_group_label_is_escaped(self):
        kv = res("a&b<img src=x>", "azurerm_key_vault", "k")
        xml = emit_drawio.emit(layout.place(self.build(synthetic([kv], []))))
        self.assertIn('value="a&amp;amp;b&amp;lt;img src=x&amp;gt;"', xml)

    def test_file_is_written_as_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "a.drawio"
            run_cli(str(GRAPH), "-o", str(out), "--title", TITLE)
            self.assertNotIn(b"\r\n", out.read_bytes())
            self.assertTrue(out.read_bytes().endswith(b"</mxfile>\n"))


class ShareableTests(unittest.TestCase):
    def test_absolute_paths_are_cut_from_notes_but_module_names_are_not(self):
        f = selection._shareable
        self.assertEqual(f("terraform.source: /home/k/repo/_envcommon/a.hcl:11: not a static string"),
                         "terraform.source: …/a.hcl:11: not a static string")
        self.assertEqual(f("module C:\\Users\\k\\mods\\vpc: open"), "module …/vpc: open")
        self.assertEqual(f("open /Users/John Smith/proj/_envcommon/x.hcl: denied"), "open …/x.hcl: denied")
        self.assertEqual(f("C:\\Users\\Jo Bloggs\\x\\y.hcl:3"), "…/y.hcl:3")
        kept = ('remote source "Azure/avm-res-network-privatednszone/azurerm"; module ../modules/vpc; '
                'git::https://example.com/acme/mods.git//x?ref=v1')
        self.assertEqual(f(kept), kept)


class OutputTests(unittest.TestCase):
    def test_golden_files(self):
        cases = [("azure", "unit", False), ("azure", "resource", False), ("azure", "unit", True),
                 ("aws", "unit", False), ("aws", "resource", False),
                 ("gcp", "unit", False), ("gcp", "resource", False)]
        for cloud, level, across in cases:
            with self.subTest(cloud=cloud, level=level, across=across):
                golden = FIX / f"{cloud}-lz.{level}{'-landscape' if across else ''}.drawio"
                xml = render(level, across, cloud)
                if os.environ.get("IACDIAGRAM_UPDATE_GOLDEN") == "1":
                    golden.write_text(xml, encoding="utf-8")
                self.assertEqual(xml, golden.read_text(encoding="utf-8"))

    def test_legend_lines_never_overlap_and_grow_with_wrapping(self):
        # The gcp unit diagram is a narrow portrait page: its first legend line wraps to three
        # lines there, and a fixed 28px cell let it run over the next one (claude-skills-ftxr).
        placed = layout.place(build_diagram("unit", "gcp"))
        boxes = layout.legend_boxes(placed.diagram, placed.page_w, placed.legend_y)
        self.assertEqual(len(boxes), len(layout.legend_lines(placed.diagram)))
        for a, b in itertools.pairwise(boxes):
            self.assertLessEqual(a.y + a.h, b.y)
        self.assertGreaterEqual(boxes[0].h, 3 * 13)  # three wrapped 10px lines
        self.assertLessEqual(boxes[-1].y + boxes[-1].h, placed.page_h)
        xml_text = render("unit", False, "gcp")
        self.assertIn(f'y="{boxes[0].y}" width="{boxes[0].w}" height="{boxes[0].h}"', xml_text)

    def test_deterministic(self):
        for cloud in CLOUDS:
            self.assertEqual(render("resource", cloud=cloud), render("resource", cloud=cloud))

    def test_xml_is_well_formed_and_every_edge_has_both_ends(self):
        for cloud, level in itertools.product(CLOUDS, ("unit", "resource")):
            cells = cells_of(render(level, cloud=cloud))
            ids = {c["id"] for c in cells}
            edges = [c for c in cells if c.get("edge") == "1"]
            self.assertTrue(edges, (cloud, level))
            for e in edges:
                self.assertIn(e["source"], ids)
                self.assertIn(e["target"], ids)

    def test_no_absolute_paths_in_output(self):
        for cloud, level in itertools.product(CLOUDS, ("unit", "resource")):
            self.assertNotRegex(render(level, cloud=cloud), r"/Users/|/home/|[A-Z]:\\\\")


class LandscapeTests(unittest.TestCase):
    """--landscape: the bands become columns, for a slide."""

    def test_bands_are_side_by_side_in_pack_order(self):
        for level in ("unit", "resource"):
            with self.subTest(level=level):
                d = build_diagram(level)
                placed = layout.place(d, across=True)
                order = [b.name for b in d.bands if b.name in placed.band_boxes]
                boxes = [placed.band_boxes[name] for name in order]
                self.assertGreater(len(boxes), 1)
                self.assertEqual({(b.y, b.h) for b in boxes}, {(boxes[0].y, boxes[0].h)})
                for left, right in itertools.pairwise(boxes):
                    self.assertLess(left.x + left.w, right.x)
                self.assertLessEqual(boxes[-1].x + boxes[-1].w, placed.page_w)

    def test_every_box_sits_inside_its_band(self):
        for level in ("unit", "resource"):
            with self.subTest(level=level):
                d = build_diagram(level)
                placed = layout.place(d, across=True)
                for n in d.nodes:
                    band, b = placed.band_boxes[n.band], placed.node_boxes[n.id]
                    self.assertTrue(band.x <= b.x and b.x + b.w <= band.x + band.w, n.id)
                    self.assertTrue(band.y <= b.y and b.y + b.h <= band.y + band.h, n.id)
                for n in d.nodes:
                    if n.group in placed.group_boxes:
                        band, g = placed.band_boxes[n.band], placed.group_boxes[n.group]
                        self.assertTrue(band.x <= g.x and g.x + g.w <= band.x + band.w, n.group)

    def test_lines_between_bands_leave_by_the_facing_side(self):
        for across, axis in ((True, "exitY"), (False, "exitX")):
            with self.subTest(across=across):
                styles = [style_map(c["style"]) for c in cells_of(render("unit", across)) if c.get("edge") == "1"]
                hinted = [st for st in styles if "exitX" in st]
                self.assertTrue(hinted)
                # columns: leave left or right at mid-height; stacked: leave top or bottom at mid-width
                self.assertEqual({st[axis] for st in hinted}, {"0.5"})

    def test_portrait_is_the_default(self):
        self.assertEqual(emit_drawio.emit(layout.place(build_diagram("unit"))), render("unit", False))

    def test_cli_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "a.drawio"
            code, err = run_cli(str(GRAPH), "-o", str(out), "--title", TITLE, "--landscape")
            self.assertEqual(code, 0, err)
            self.assertEqual(out.read_text(encoding="utf-8"), render("unit", True))


class RoutingHintTests(unittest.TestCase):
    def test_icon_labels_are_routing_obstacles(self):
        # draw.io's libavoid router only steers around a label under an icon when labelPerimeter=1
        for cloud, level in itertools.product(CLOUDS, ("unit", "resource")):
            with self.subTest(cloud=cloud, level=level):
                icons = [style_map(c["style"]) for c in cells_of(render(level, cloud=cloud))
                         if "image" in style_map(c.get("style", "")) or "resIcon" in style_map(c.get("style", ""))
                         or style_map(c.get("style", "")).get("shape", "").startswith("mxgraph.")]
                self.assertTrue(icons)
                self.assertTrue(all(st.get("labelPerimeter") == "1" for st in icons))

    def test_a_frame_title_is_its_own_cell_so_the_router_avoids_it(self):
        """A label on the frame cell is not an obstacle, and lines ran through the title. The frame carries no
        value; a text cell over its head does, and lies inside the frame, above the icons."""
        for cloud in CLOUDS:
            with self.subTest(cloud=cloud):
                placed = layout.place(build_diagram("resource", cloud))
                cells = {c["id"]: c for c in cells_of(emit_drawio.emit(placed))}
                titles = sorted(i for i in cells if i.startswith("gt"))
                self.assertEqual(len(titles), len(placed.group_boxes))
                for tid in titles:
                    frame = cells["g" + tid[2:]]
                    self.assertEqual(frame["value"], "")
                    self.assertTrue(cells[tid]["style"].startswith("text;"))
                    self.assertTrue(cells[tid]["value"])
                icons = list(placed.node_boxes.values())
                for g, box in placed.group_boxes.items():
                    for b in icons:
                        if box.x <= b.x < box.x + box.w and box.y <= b.y < box.y + box.h:
                            self.assertGreaterEqual(b.y, box.y + layout.GROUP_HEAD, g)  # no icon under the title

    def test_a_service_without_an_icon_is_a_plain_box_with_its_name(self):
        d = build_diagram("resource", "gcp")
        folder = next(n for n in d.nodes if n.service and n.service.key == "org_policy")
        self.assertEqual(folder.label, "Organization policy")
        cells = cells_of(render("resource", cloud="gcp"))
        plain = [c for c in cells if c.get("value", "").startswith("<b>Organization policy")]
        self.assertEqual(len(plain), 1)
        self.assertTrue(plain[0]["style"].startswith("rounded=1;"))


class CliTests(unittest.TestCase):
    def test_writes_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "a.drawio"
            code, err = run_cli(str(GRAPH), "-o", str(out), "--title", TITLE)
            self.assertEqual(code, 0, err)
            self.assertEqual(out.read_text(encoding="utf-8"), render("unit"))
            self.assertIn("unit level, 8 boxes (1 not read)", err)
            self.assertIn("band governance (directory 'management-groups')", err)

    def test_refuses_mixed_clouds_and_names_the_votes(self):
        """One cloud per diagram. A mixed estate is refused, not drawn with one cloud's bands, and the
        refusal names what it counted so the caller can pick with --cloud."""
        doc = load_doc()
        node = copy.deepcopy(next(n for n in doc["nodes"] if n.get("type") == "azurerm_firewall"))
        node.update(id="x:aws_vpc.main", ref="aws_vpc.main", type="aws_vpc", provider_prefix="aws")
        doc["nodes"].append(node)
        with tempfile.TemporaryDirectory() as tmp:
            g = pathlib.Path(tmp) / "g.json"
            g.write_text(json.dumps(doc))
            code, err = run_cli(str(g), "-o", str(pathlib.Path(tmp) / "o.drawio"))
        self.assertEqual(code, 1)
        self.assertIn("more than one cloud", err)
        self.assertRegex(err, r"azure \(\d+\), aws \(1\)")
        self.assertIn("--cloud", err)

    def test_cloud_flag_draws_one_cloud_and_says_what_it_left_out(self):
        nodes = [res("a/net", "aws_vpc", "x"), res("a/net", "aws_s3_bucket", "z"),
                 res("b/net", "google_compute_network", "y")]
        with tempfile.TemporaryDirectory() as tmp:
            g, out = pathlib.Path(tmp) / "g.json", pathlib.Path(tmp) / "o.drawio"
            g.write_text(json.dumps(synthetic(nodes, [])))
            for cloud, left_out in (("aws", "google (1)"), ("gcp", "aws (2)")):
                with self.subTest(cloud=cloud):
                    code, err = run_cli(str(g), "-o", str(out), "--level", "resource", "--cloud", cloud)
                    self.assertEqual(code, 0, err)
                    self.assertIn(f"resources of other providers left out: {left_out}", err)
            self.assertEqual(run_cli(str(g), "-o", str(out), "--cloud", "nope")[0], 1)

    def test_azapi_and_azurerm_are_one_cloud(self):
        g = read.parse(synthetic([res("u1", "azapi_resource", "a"), res("u1", "azurerm_key_vault", "k")], []))
        self.assertEqual(classify.detect_cloud(g, classify.all_packs())[0].name, "azure")

    def test_refusal_says_why_when_no_unit_could_be_read(self):
        doc = load_doc()
        doc["nodes"], doc["edges"] = [], []
        for u in doc["units"]:
            u["readable"] = False
            u.pop("source", None)
        doc["unreadable_units"] = [{"unit": u["name"], "error": "terraform.source: not a static string",
                                    "dependencies_known": True} for u in doc["units"]]
        with tempfile.TemporaryDirectory() as tmp:
            g = pathlib.Path(tmp) / "g.json"
            g.write_text(json.dumps(doc))
            code, err = run_cli(str(g), "-o", str(pathlib.Path(tmp) / "o.drawio"))
        self.assertEqual(code, 1)
        self.assertIn("could not read any of the 8 unit(s)", err)

    def test_refusal_names_the_providers_it_found(self):
        doc = load_doc()
        for n in doc["nodes"]:
            if n.get("provider_prefix") == "azurerm":
                n["provider_prefix"], n["type"] = "oci", "oci_" + n["type"].split("_", 1)[1]
        for u in doc["units"]:
            u.pop("source", None)
        with tempfile.TemporaryDirectory() as tmp:
            g = pathlib.Path(tmp) / "g.json"
            g.write_text(json.dumps(doc))
            code, err = run_cli(str(g), "-o", str(pathlib.Path(tmp) / "o.drawio"))
        self.assertEqual(code, 1)
        self.assertIn("providers oci, and no pack covers them", err)

    def test_refuses_resource_level_on_units_only_export(self):
        doc = load_doc()
        doc["level"] = "unit"
        for key in ("nodes", "edges", "unresolved"):
            doc.pop(key)
        with tempfile.TemporaryDirectory() as tmp:
            g = pathlib.Path(tmp) / "g.json"
            g.write_text(json.dumps(doc))
            out = str(pathlib.Path(tmp) / "o.drawio")
            code, err = run_cli(str(g), "-o", out, "--level", "resource", "--cloud", "azure")
        self.assertEqual(code, 1)
        self.assertIn("--units-only", err)


@unittest.skipUnless(shutil.which("tgreach"), "tgreach not installed")
class FixtureTests(unittest.TestCase):
    def test_fixture_graph_is_current(self):
        """Each committed graph is what tgreach exports from its committed fixture estate."""
        for cloud in CLOUDS:
            with self.subTest(cloud=cloud):
                out = subprocess.run(["tgreach", "graph", "--live", "live", "--json"], cwd=FIX / f"{cloud}-lz",
                                     capture_output=True, text=True, check=True).stdout
                fresh = json.loads(out)
                committed = json.loads((FIX / f"{cloud}-lz.graph.json").read_text(encoding="utf-8"))
                for doc in (fresh, committed):
                    doc.pop("tgreach_version")
                self.assertEqual(fresh, committed)


if __name__ == "__main__":
    unittest.main()
