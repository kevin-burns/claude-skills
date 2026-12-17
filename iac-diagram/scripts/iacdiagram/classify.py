"""Stage 2: resource type or module source -> service and band, from a cloud pack.

Cloud knowledge lives in packs/<cloud>.json, not here. This module only applies a pack:
adding a service or a cloud is a data edit.
"""

from __future__ import annotations

import json
import pathlib
import re
from collections import Counter

from .model import Band, Graph, Service, Unit

PACK_DIR = pathlib.Path(__file__).resolve().parent.parent / "packs"


class PackError(ValueError):
    pass


class Pack:
    def __init__(self, doc: dict):
        self.name = doc["pack"]
        self.label = doc["label"]
        self.providers = set(doc["providers"])
        self.source_hints = [re.compile(h) for h in doc.get("module_source_hints", [])]
        self.icon_base = doc["icon_base"]
        self.icon_forms: dict[str, str] = doc["icon_forms"]
        self.default_form = doc["default_form"]
        # Embedded-image icons live in their own data file, named by the pack, keyed by upstream title.
        self.image_data: dict[str, str] = {}
        if "image_data" in doc:
            icons = json.loads((PACK_DIR / doc["image_data"]).read_text(encoding="utf-8"))["icons"]
            self.image_data = {i["title"]: i["svg_base64"] for i in icons}
        if self.default_form not in self.icon_forms:
            raise PackError(f"pack {self.name}: default_form {self.default_form} is not in icon_forms")
        self.bands = [Band(b["name"], b["label"]) for b in doc["bands"]]
        self.band_names = [b.name for b in self.bands]
        self.path_keywords = {b["name"]: set(b["path_keywords"]) for b in doc["bands"]}
        self.default_band = doc["default_band"]
        self.hidden_types = set(doc.get("hidden_types", []))
        self.fold_into: dict[str, str] = doc.get("fold_into", {})
        self.services: dict[str, Service] = {}
        self.by_type: dict[str, Service] = {}
        self.by_module: list[tuple[str, Service]] = []
        for key, s in sorted(doc["services"].items()):
            icon, style = self._icon(key, s)
            svc = Service(key, s["label"], icon, s.get("band"), int(s["rank"]), style)
            if svc.band is not None and svc.band not in self.band_names:
                raise PackError(f"pack {self.name}: service {key} names unknown band {svc.band}")
            self.services[key] = svc
            for t in s.get("types", []):
                if t in self.by_type:
                    raise PackError(f"pack {self.name}: type {t} is in two services")
                self.by_type[t] = svc
            for m in s.get("modules", []):
                self.by_module.append((m.lower(), svc))
        # Longest pattern first, so "avm-ptn-alz-sub-vending" wins over "avm-ptn-alz".
        self.by_module.sort(key=lambda p: (-len(p[0]), p[0]))
        for inner, outer in self.fold_into.items():
            if inner not in self.services or outer not in self.services:
                raise PackError(f"pack {self.name}: fold_into {inner} -> {outer} names an unknown service")
        if self.default_band not in self.band_names:
            raise PackError(f"pack {self.name}: default_band {self.default_band} is not a band")

    def _icon(self, key: str, s: dict) -> tuple[str | None, str]:
        """The icon reference and its draw.io style, from the service's form template.

        A form is a style template with {icon} and, for the coloured AWS and Google stencils, {color}.
        A service with an "image" (a title in the pack's image data) is drawn from that embedded SVG instead."""
        if s.get("image"):
            title = s["image"]
            if "embedded" not in self.icon_forms:
                raise PackError(f"pack {self.name}: service {key} names an image, but the pack has no embedded form")
            if s["icon"] is not None:
                raise PackError(f"pack {self.name}: service {key} names both a stencil icon and an image")
            if title not in self.image_data:
                raise PackError(f"pack {self.name}: service {key} names image {title!r}, not in the image data")
            return f"image:{title}", self.icon_forms["embedded"].format(data=self.image_data[title])
        if s["icon"] is None:
            return None, ""
        form = s.get("form", self.default_form)
        if form not in self.icon_forms:
            raise PackError(f"pack {self.name}: service {key} names unknown icon form {form}")
        icon = self.icon_base + s["icon"]
        color = s.get("color", "")
        if "{color}" in self.icon_forms[form] and not color:
            raise PackError(f"pack {self.name}: service {key} uses form {form}, which needs a color")
        return icon, self.icon_forms[form].format(icon=icon, color=color)

    def service_for_type(self, rtype: str) -> Service | None:
        return self.by_type.get(rtype)

    def service_for_source(self, source: str | None) -> Service | None:
        if not source:
            return None
        low = source.lower()
        for pattern, svc in self.by_module:
            if pattern in low:
                return svc
        return None

    def claims_source(self, source: str | None) -> bool:
        return bool(source) and any(h.search(source) for h in self.source_hints)


def load_pack(name: str) -> Pack:
    path = PACK_DIR / f"{name}.json"
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in PACK_DIR.glob("*.json")))
        raise PackError(f"no pack '{name}' (packs: {known})")
    return Pack(json.loads(path.read_text(encoding="utf-8")))


def all_packs() -> list[Pack]:
    return [Pack(json.loads(p.read_text(encoding="utf-8"))) for p in sorted(PACK_DIR.glob("*.json"))]


def detect_cloud(graph: Graph, packs: list[Pack]) -> tuple[Pack | None, Counter]:
    """Count resources and unit/module sources per pack. Returns the single cloud, or None."""
    votes: Counter = Counter()
    for n in graph.nodes:
        if n.kind in ("resource", "data") and n.provider_prefix:
            for p in packs:
                if n.provider_prefix in p.providers:
                    votes[p.name] += 1
        if n.kind == "module":
            for p in packs:
                if p.claims_source(n.source):
                    votes[p.name] += 1
    for u in graph.units:
        for p in packs:
            if p.claims_source(u.source):
                votes[p.name] += 1
    clouds = [name for name, _ in votes.most_common()]
    if len(clouds) == 1:
        return next(p for p in packs if p.name == clouds[0]), votes
    return None, votes


def unit_band(unit: Unit, resources: list[Service], pack: Pack) -> tuple[str, str]:
    """The band a unit sits in, and why.

    1. The shallowest directory segment that names a band: the author's own organisation of
       the tree outranks anything inferred (workloads/app1/network is a workload, even though
       a virtual network alone says nothing).
    2. Otherwise the highest-ranked service in the unit that has a fixed band.
    3. Otherwise the pack's default band.
    """
    for seg in unit.name.lower().split("/"):
        for band in pack.band_names:
            if seg in pack.path_keywords[band]:
                return band, f"directory '{seg}'"
    fixed = sorted((s for s in resources if s.band), key=lambda s: (-s.rank, s.key))
    if fixed:
        return fixed[0].band, f"contains {fixed[0].label}"
    return pack.default_band, "default"


def dominant(services: list[Service]) -> Service | None:
    """The service that stands for a unit: highest rank, then most frequent, then name."""
    if not services:
        return None
    counts = Counter(s.key for s in services)
    return sorted(set(services), key=lambda s: (-s.rank, -counts[s.key], s.key))[0]
