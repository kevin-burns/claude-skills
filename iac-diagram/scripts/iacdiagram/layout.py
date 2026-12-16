"""Stage 4: bands -> coordinates. Pure: no I/O, no XML.

Lessons carried over (ideas only) from earlier draw.io work:
- bands are assigned by the pack, not inferred from edges
- every cell gets absolute page coordinates; bands and unit frames are background boxes,
  never containers (nesting cells in a swimlane piles them up)
- within a band, order by longest dependency path, not alphabetically: fewer crossings
"""

from __future__ import annotations

import math
from collections import defaultdict

from .model import Box, Diagram, Placed

MARGIN = 40
TITLE_H = 56
BAND_GAP = 24
BAND_HEAD = 34
BAND_PAD = 20
CELL_W = 150
CELL_H = 124
ICON = 56
GROUP_HEAD = 28
GROUP_PAD = 12
GROUP_GAP = 24
UNIT_COLS = 6
GROUP_MAX_COLS = 4
BAND_MAX_W = 1500
LEGEND_H = 30


def depths(diagram: Diagram) -> dict[str, int]:
    """Longest path from a node with no inputs. Cycles are cut by an iteration cap."""
    preds = defaultdict(set)
    for e in diagram.edges:
        if not e.association:
            preds[e.dst].add(e.src)
    depth = {n.id: 0 for n in diagram.nodes}
    for _ in range(len(depth)):
        changed = False
        for nid in sorted(depth):
            d = max((depth[p] + 1 for p in preds[nid] if p in depth), default=0)
            if d != depth[nid]:
                depth[nid] = d
                changed = True
        if not changed:
            break
    return depth


def place(diagram: Diagram) -> Placed:
    depth = depths(diagram)
    by_band = defaultdict(list)
    for n in diagram.nodes:
        by_band[n.band].append(n)
    used_bands = [b for b in diagram.bands if by_band.get(b.name)]

    # First pass: each band's content laid out from (0, 0); width and height measured.
    content: dict[str, tuple[dict[str, Box], dict[str, Box], int, int]] = {}
    for band in used_bands:
        nodes = by_band[band.name]
        node_boxes: dict[str, Box] = {}
        group_boxes: dict[str, Box] = {}
        if diagram.level == "unit":
            nodes.sort(key=lambda n: (depth[n.id], n.label, n.id))
            for i, n in enumerate(nodes):
                col, row = i % UNIT_COLS, i // UNIT_COLS
                node_boxes[n.id] = _icon(col * CELL_W, row * CELL_H)
            cols = min(len(nodes), UNIT_COLS)
            w, h = cols * CELL_W, math.ceil(len(nodes) / UNIT_COLS) * CELL_H
        else:
            groups = defaultdict(list)
            for n in nodes:
                groups[n.group].append(n)
            order = sorted(groups, key=lambda g: (min(depth[n.id] for n in groups[g]), g))
            x = y = row_h = w = 0
            for g in order:
                members = sorted(groups[g], key=lambda n: (depth[n.id], n.label, n.id))
                cols = min(GROUP_MAX_COLS, max(1, math.ceil(math.sqrt(len(members)))))
                rows = math.ceil(len(members) / cols)
                gw, gh = cols * CELL_W + 2 * GROUP_PAD, rows * CELL_H + GROUP_HEAD + GROUP_PAD
                if x and x + gw > BAND_MAX_W:
                    x, y, row_h = 0, y + row_h + GROUP_GAP, 0
                group_boxes[g] = Box(x, y, gw, gh)
                for i, n in enumerate(members):
                    node_boxes[n.id] = _icon(x + GROUP_PAD + (i % cols) * CELL_W, y + GROUP_HEAD + (i // cols) * CELL_H)
                x += gw + GROUP_GAP
                row_h = max(row_h, gh)
                w = max(w, x - GROUP_GAP)
            h = y + row_h
        content[band.name] = (node_boxes, group_boxes, w, h)

    band_w = max((c[2] for c in content.values()), default=CELL_W) + 2 * BAND_PAD
    page_w = band_w + 2 * MARGIN

    band_boxes, group_boxes, node_boxes = {}, {}, {}
    y = MARGIN + TITLE_H
    for band in used_bands:
        nb, gb, w, h = content[band.name]
        bh = BAND_HEAD + h + BAND_PAD
        band_boxes[band.name] = Box(MARGIN, y, band_w, bh)
        ox, oy = MARGIN + BAND_PAD + (band_w - 2 * BAND_PAD - w) // 2, y + BAND_HEAD
        for k, b in gb.items():
            group_boxes[k] = Box(b.x + ox, b.y + oy, b.w, b.h)
        for k, b in nb.items():
            node_boxes[k] = Box(b.x + ox, b.y + oy, b.w, b.h)
        y += bh + BAND_GAP

    legend_y = y
    page_h = legend_y + LEGEND_H * (2 + len(diagram.notes)) + MARGIN
    return Placed(diagram, page_w, page_h, band_boxes, group_boxes, node_boxes, legend_y)


def _icon(cx: int, cy: int) -> Box:
    return Box(cx + (CELL_W - ICON) // 2, cy + 12, ICON, ICON)
