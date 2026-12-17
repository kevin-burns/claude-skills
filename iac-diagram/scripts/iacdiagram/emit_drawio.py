"""Stage 5: positioned diagram -> draw.io XML. The only module that knows draw.io.

Written directly, not through the draw.io MCP: the output is deterministic and testable
byte for byte. Export to PNG/SVG/PDF is left to the draw.io CLI.
"""

from __future__ import annotations

import html

from .layout import GROUP_HEAD
from .model import Box, Placed

BAND_FILLS = ["#eef3f8", "#f1f6ee", "#f7f2ec", "#f2eff7", "#f7f7f4", "#eef6f6"]
BAND_STROKE = "#c9d3de"
LABEL_W = 136  # below CELL_W in layout.py, so neighbouring labels do not touch


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def _label(*parts: tuple[str, str]) -> str:
    """HTML label from (text, style) pairs; style is '', 'b' or 'i'. Empty texts dropped."""
    out = []
    for text, tag in parts:
        if not text:
            continue
        t = html.escape(text, quote=False)
        out.append(f"<{tag}>{t}</{tag}>" if tag else t)
    return "<br>".join(out)


def _vertex(cid: str, value: str, style: str, b: Box) -> str:
    return (f'<mxCell id="{cid}" value="{_attr(value)}" style="{_attr(style)}" vertex="1" parent="1">'
            f'<mxGeometry x="{b.x}" y="{b.y}" width="{b.w}" height="{b.h}" as="geometry"/></mxCell>')


def emit(placed: Placed) -> str:
    d = placed.diagram
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']

    cells.append(_vertex("title", _label((d.title, "b"), (f"{d.cloud} · {d.level} level · drawn from IaC", "")),
                         "text;html=1;align=left;verticalAlign=top;fontSize=18;spacingLeft=0;",
                         Box(40, 30, placed.page_w - 80, 50)))

    band_index = {}
    for i, band in enumerate(b for b in d.bands if b.name in placed.band_boxes):
        band_index[band.name] = i
        cells.append(_vertex(
            f"band-{band.name}", band.label,
            f"rounded=1;arcSize=2;whiteSpace=wrap;html=1;fillColor={BAND_FILLS[i % len(BAND_FILLS)]};"
            f"strokeColor={BAND_STROKE};align=left;verticalAlign=top;spacingLeft=12;spacingTop=6;"
            "fontSize=14;fontStyle=1;fontColor=#33475b;",
            placed.band_boxes[band.name]))

    for i, g in enumerate(sorted(placed.group_boxes), start=1):
        box = placed.group_boxes[g]
        # The frame has no label of its own: its title is a separate text cell over the frame's head, so
        # draw.io's router (libavoid, `--layout orthogonalEdge`) sees the title as an obstacle and takes
        # lines around it. A label on the frame cell is not an obstacle, and lines ran through it.
        cells.append(_vertex(
            f"g{i}", "",
            "rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#9aa9b8;dashed=1;",
            box))
        cells.append(_vertex(
            f"gt{i}", html.escape(g, quote=False),
            "text;html=1;align=left;verticalAlign=top;spacingLeft=8;spacingTop=2;fontSize=11;fontColor=#5a6b7c;"
            "whiteSpace=wrap;",
            Box(box.x, box.y, box.w, GROUP_HEAD)))

    ids = {}
    nodes = {n.id: n for n in d.nodes}
    for i, nid in enumerate(sorted(placed.node_boxes), start=1):
        ids[nid] = f"n{i}"
        n = nodes[nid]
        value = _label((n.label, "b"), (n.sublabel, ""), (n.note, "i"))
        if n.service and n.service.style:
            # labelPerimeter=1: draw.io's router (libavoid, `--layout orthogonalEdge`) then treats the label
            # under the icon as an obstacle, so lines go around the text instead of through it
            style = (n.service.style +
                     "aspect=fixed;html=1;align=center;verticalAlign=top;verticalLabelPosition=bottom;"
                     "labelPerimeter=1;"
                     f"labelBackgroundColor=none;fontSize=11;whiteSpace=wrap;labelWidth={LABEL_W};")
            if not n.certain:
                style += "opacity=45;"
            box = placed.node_boxes[nid]
        else:
            style = ("rounded=1;whiteSpace=wrap;html=1;fontSize=10;fillColor=#f5f5f5;strokeColor=#8c8c8c;"
                     "fontColor=#333333;")
            if not n.certain:
                style += "dashed=1;"
            b = placed.node_boxes[nid]
            box = Box(b.x - 30, b.y, b.w + 60, b.h)
        cells.append(_vertex(ids[nid], value, style, box))

    node_band = {n.id: band_index.get(n.band, 0) for n in d.nodes}
    for i, e in enumerate(d.edges, start=1):
        if e.src not in ids or e.dst not in ids:
            continue
        style = "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;jettySize=auto;"
        if e.association:
            style += "endArrow=none;strokeColor=#7a9cc6;"
        elif not e.certain:
            style += "endArrow=block;endFill=1;dashed=1;dashPattern=2 4;strokeColor=#b3b3b3;"
        elif e.ordering:
            style += "endArrow=open;dashed=1;strokeColor=#999999;"
        else:
            style += "endArrow=block;endFill=1;strokeColor=#4d4d4d;"
        sb, db = node_band[e.src], node_band[e.dst]
        if sb != db:  # across bands: leave and enter on the faces that point at each other
            fwd = sb < db
            if placed.across:
                ex, ey, nx, ny = ("1", "0.5", "0", "0.5") if fwd else ("0", "0.5", "1", "0.5")
            else:
                ex, ey, nx, ny = ("0.5", "1", "0.5", "0") if fwd else ("0.5", "0", "0.5", "1")
            style += f"exitX={ex};exitY={ey};exitDx=0;exitDy=0;entryX={nx};entryY={ny};entryDx=0;entryDy=0;"
        cells.append(f'<mxCell id="e{i}" style="{_attr(style)}" edge="1" parent="1" source="{ids[e.src]}" '
                     f'target="{ids[e.dst]}"><mxGeometry relative="1" as="geometry"/></mxCell>')

    legend = [
        "Solid arrow: an output feeds an input (arrow points at the consumer). Dashed grey: order only, "
        "or uncertain. Plain line: associated (assignment, association, diagnostics). Faded: not read.",
        "Advisory: drawn from the code, not from state. Lookups by name, external code and drift are not shown.",
    ] + d.notes
    y = placed.legend_y
    for i, text in enumerate(legend, start=1):
        cells.append(_vertex(f"legend{i}", html.escape(text, quote=False),
                             "text;html=1;align=left;verticalAlign=top;fontSize=10;fontColor=#5a6b7c;whiteSpace=wrap;",
                             Box(40, y, placed.page_w - 80, 28)))
        y += 30

    body = "".join(cells)
    return (f'<mxfile host="iac-diagram"><diagram id="iac-diagram" name="{_attr(d.title)}">'
            f'<mxGraphModel grid="0" page="1" pageScale="1" pageWidth="{placed.page_w}" '
            f'pageHeight="{placed.page_h}" math="0" shadow="0"><root>{body}</root></mxGraphModel>'
            '</diagram></mxfile>\n')
