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
ACROSS_UNIT_COLS = 3
ACROSS_BAND_MAX_W = 700
ACROSS_BAND_MIN_W = 240
LEGEND_H = 30       # one legend cell of up to two lines, and the step to the next
LEGEND_LINE_H = 13  # one wrapped line of the 10px legend text
LEGEND_CHAR_W = 5.6  # a little over the average 10px Helvetica glyph, so wrapping is overestimated
LEGEND_TEXT = (
    "Solid arrow: an output feeds an input (arrow points at the consumer). Dashed grey: order only, "
    "or uncertain. Plain line: associated (assignment, association, diagnostics). Faded: not read.",
    "Advisory: drawn from the code, not from state. Lookups by name, external code and drift are not shown.",
)


def legend_lines(diagram: Diagram) -> list[str]:
    """The legend, then one line per note: what the emitter writes under the bands."""
    return list(LEGEND_TEXT) + list(diagram.notes)


def _wrapped_lines(text: str, width: int) -> int:
    """How many lines draw.io's word wrap needs for `text` in a cell `width` wide (estimate)."""
    per_line = max(1, int((width - 4) / LEGEND_CHAR_W))
    lines, used = 1, 0
    for word in text.split():
        need = len(word) if used == 0 else used + 1 + len(word)
        if need <= per_line:
            used = need
        else:
            lines += 1
            used = min(len(word), per_line)
    return lines


def legend_boxes(diagram: Diagram, page_w: int, legend_y: int) -> list[Box]:
    """One box per legend line, each tall enough for its text wrapped at the page width.

    A fixed height let a long line wrap over the next one on a narrow portrait page.
    """
    width = page_w - 2 * MARGIN
    boxes, y = [], legend_y
    for text in legend_lines(diagram):
        h = max(LEGEND_H - 2, _wrapped_lines(text, width) * LEGEND_LINE_H + 2)
        boxes.append(Box(MARGIN, y, width, h))
        y += h + 2
    return boxes


def _legend_bottom(diagram: Diagram, page_w: int, legend_y: int) -> int:
    last = legend_boxes(diagram, page_w, legend_y)[-1]
    return last.y + last.h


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


def place(diagram: Diagram, across: bool = False) -> Placed:
    """Stacked bands (portrait, for a document) or bands side by side (landscape, for a slide)."""
    depth = depths(diagram)
    band_max_w = ACROSS_BAND_MAX_W if across else BAND_MAX_W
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
            per_row = min(ACROSS_UNIT_COLS, math.ceil(math.sqrt(len(nodes)))) if across else UNIT_COLS
            for i, n in enumerate(nodes):
                col, row = i % per_row, i // per_row
                node_boxes[n.id] = _icon(col * CELL_W, row * CELL_H)
            cols = min(len(nodes), per_row)
            w, h = cols * CELL_W, math.ceil(len(nodes) / per_row) * CELL_H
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
                if x and x + gw > band_max_w:
                    x, y, row_h = 0, y + row_h + GROUP_GAP, 0
                group_boxes[g] = Box(x, y, gw, gh)
                for i, n in enumerate(members):
                    node_boxes[n.id] = _icon(x + GROUP_PAD + (i % cols) * CELL_W, y + GROUP_HEAD + (i // cols) * CELL_H)
                x += gw + GROUP_GAP
                row_h = max(row_h, gh)
                w = max(w, x - GROUP_GAP)
            h = y + row_h
        content[band.name] = (node_boxes, group_boxes, w, h)

    band_boxes, group_boxes, node_boxes = {}, {}, {}
    if across:
        return _place_across(diagram, used_bands, content)

    band_w = max((c[2] for c in content.values()), default=CELL_W) + 2 * BAND_PAD
    page_w = band_w + 2 * MARGIN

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
    page_h = _legend_bottom(diagram, page_w, legend_y) + MARGIN
    return Placed(diagram, page_w, page_h, band_boxes, group_boxes, node_boxes, legend_y)


def _place_across(diagram: Diagram, used_bands, content) -> Placed:
    """Bands as columns, left to right in the pack's order; content centred in each column."""
    band_h = BAND_HEAD + max((c[3] for c in content.values()), default=CELL_H) + BAND_PAD
    band_boxes, group_boxes, node_boxes = {}, {}, {}
    x, top = MARGIN, MARGIN + TITLE_H
    for band in used_bands:
        nb, gb, w, h = content[band.name]
        bw = max(w + 2 * BAND_PAD, ACROSS_BAND_MIN_W)
        band_boxes[band.name] = Box(x, top, bw, band_h)
        ox = x + (bw - w) // 2
        oy = top + BAND_HEAD + (band_h - BAND_HEAD - BAND_PAD - h) // 2
        for k, b in gb.items():
            group_boxes[k] = Box(b.x + ox, b.y + oy, b.w, b.h)
        for k, b in nb.items():
            node_boxes[k] = Box(b.x + ox, b.y + oy, b.w, b.h)
        x += bw + BAND_GAP
    page_w = max(x - BAND_GAP + MARGIN, 2 * MARGIN + CELL_W)
    legend_y = top + band_h + BAND_GAP
    page_h = _legend_bottom(diagram, page_w, legend_y) + MARGIN
    return Placed(diagram, page_w, page_h, band_boxes, group_boxes, node_boxes, legend_y, across=True)


def _icon(cx: int, cy: int) -> Box:
    return Box(cx + (CELL_W - ICON) // 2, cy + 12, ICON, ICON)
