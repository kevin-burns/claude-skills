"""The plain model every policy stage works on.

Nothing here knows the tgreach JSON shape or draw.io XML. read.py builds a Graph from the
JSON; classify, selection and layout work on these types only; emit_drawio.py turns the
positioned result into XML. A schema change in tgreach touches read.py alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Unit:
    name: str
    readable: bool
    source: str | None


@dataclass(frozen=True)
class UnitDep:
    dependent: str
    dependency: str
    ordering_only: bool


@dataclass(frozen=True)
class GNode:
    """One block of configuration, as tgreach exported it."""

    id: str
    unit: str
    module: str
    ref: str
    kind: str
    layer: str
    type: str | None = None
    provider_prefix: str | None = None
    source: str | None = None
    source_dir: str | None = None
    placeholder: str | None = None


@dataclass(frozen=True)
class GEdge:
    dependency: str
    dependent: str
    widened_only: bool
    ordering_only: bool = False  # depends_on / replace_triggered_by only: order, not data


@dataclass
class Graph:
    """The facts: what tgreach read, and where it says the reading is incomplete."""

    input: str
    level: str
    tgreach_version: str
    units: list[Unit]
    unit_deps: list[UnitDep]
    nodes: list[GNode]
    edges: list[GEdge]
    unreadable: dict[str, str]
    dependencies_unknown: set[str]
    opaque_modules: set[str]
    unresolved: int
    not_read: list[str]
    advisory: str


@dataclass(frozen=True)
class Service:
    key: str
    label: str
    icon: str | None  # the library reference (a URL or a shape name); None: classified, but no icon was found for it
    band: str | None
    rank: int
    style: str = ""  # the draw.io style that draws the icon; empty when there is no icon


@dataclass
class DNode:
    """A box that will be drawn."""

    id: str
    label: str
    sublabel: str
    service: Service | None
    band: str
    group: str
    certain: bool
    note: str = ""
    count: int = 1


@dataclass(frozen=True)
class DEdge:
    src: str
    dst: str
    ordering: bool
    certain: bool
    association: bool = False  # drawn without an arrow: neither end feeds the other


@dataclass
class Band:
    name: str
    label: str


@dataclass
class Diagram:
    """What to draw, before positions: chosen nodes and edges, grouped into bands."""

    title: str
    level: str
    cloud: str
    bands: list[Band]
    nodes: list[DNode]
    edges: list[DEdge]
    notes: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int


@dataclass
class Placed:
    """The diagram with coordinates: what the emitter needs and nothing more."""

    diagram: Diagram
    page_w: int
    page_h: int
    band_boxes: dict[str, Box]
    group_boxes: dict[str, Box]
    node_boxes: dict[str, Box]
    legend_y: int
    across: bool = False  # bands side by side (columns) instead of stacked
