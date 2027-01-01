"""Create or fix Excalidraw arrows so they are bound to the shapes they connect.

A hand-written arrow is just a line near two boxes: move a box in Excalidraw and the
arrow stays behind. This script puts each arrow's ends exactly on a shape edge and
writes `startBinding` / `endBinding` on the arrow and `boundElements` on both shapes,
so the diagram stays connected when edited.

Usage (stdlib only):
    python3 bind_arrows.py <diagram.excalidraw> --spec links.json
    python3 bind_arrows.py <diagram.excalidraw> --spec '[{"arrow":"a1","from":"A","to":"B"}]'
    python3 bind_arrows.py <diagram.excalidraw> --check      # list unbound arrows; skips "customData": {"free": true}
    python3 bind_arrows.py <diagram.excalidraw> --upgrade    # add fixedPoint to older bindings, moving nothing

Each link in the spec:
    arrow        id of the arrow (created when missing, otherwise its geometry is replaced)
    from, to     ids of the start and end shapes
    from_side    l | r | t | b   edge of the start shape (default r)
    to_side      l | r | t | b   edge of the end shape   (default l)
    from_at      optional point along that edge, in absolute scene coordinates: y for l/r, x for
                 t/b (default: edge centre). Must lie within the edge.
    to_at        same for the end
    via          optional list of [x, y] waypoints for an elbow, in absolute scene coordinates
    color, dashed, head   style when the arrow is created (head: arrow | none)

Ends sit on the shape's outline: the box edge for rectangles, text and images, the true outline
for ellipses and diamonds. Rotated shapes are refused. `--spec` takes inline JSON (it starts with
`[`) or a path to a JSON file. Exit code: 0 when every arrow passes the check, 1 otherwise, 2 on
a bad spec.

Tip: give both ends the same `from_at`/`to_at` (and shapes whose centres line up) to get a
straight arrow.

Each binding carries two encodings of the same attachment point, because Excalidraw changed
format: `fixedPoint` (the point as a fraction of the shape's width and height) with
`mode: "orbit"`, which current Excalidraw reads and keeps when a shape is moved, and the older
`focus` / `gap`. Checked on excalidraw.com 2027-01-01: with `focus` alone, an arrow attached off
the middle of an edge drifted to another point on the first drag; with `fixedPoint` it stayed.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import zlib
from pathlib import Path

SIDES = {"l", "r", "t", "b"}
NOT_A_SHAPE = {"arrow", "line", "freedraw"}


class SpecError(ValueError):
    """A link that cannot be applied; main() reports it and exits 2."""


def edge_point(shape: dict, side: str, at: float | None) -> tuple[float, float]:
    """The point on the shape's outline on that side, at scene coordinate `at` along it."""
    x, y, w, h = shape["x"], shape["y"], shape["width"], shape["height"]
    cx, cy = x + w / 2, y + h / 2
    vertical = side in ("l", "r")
    lo, hi = (y, y + h) if vertical else (x, x + w)
    if at is None:
        at = cy if vertical else cx
    elif not lo <= at <= hi:
        raise SpecError(f"'{shape['id']}': {at} is outside its {side} edge ({lo}..{hi}); "
                        "from_at and to_at are absolute scene coordinates")
    # How far the outline sits in from the bounding box at this point (0 for a rectangle).
    half_along, half_across = (h / 2, w / 2) if vertical else (w / 2, h / 2)
    t = (at - (cy if vertical else cx)) / half_along if half_along else 0
    kind = shape.get("type")
    if kind == "ellipse":
        inset = half_across * (1 - math.sqrt(max(0.0, 1 - t * t)))
    elif kind == "diamond":
        inset = half_across * abs(t)
    else:
        inset = 0
    if side == "l":
        return (x + inset, at)
    if side == "r":
        return (x + w - inset, at)
    if side == "t":
        return (at, y + inset)
    return (at, y + h - inset)


def focus(shape: dict, side: str, pt: tuple[float, float]) -> float:
    """Legacy `focus`: offset of the attachment point from the edge centre, -1..1."""
    if side in ("l", "r"):
        half, offset = shape["height"] / 2, pt[1] - (shape["y"] + shape["height"] / 2)
    else:
        half, offset = shape["width"] / 2, pt[0] - (shape["x"] + shape["width"] / 2)
    # A zero-size side (a text element with height 0) has no extent to offset along.
    return round(offset / half, 3) if half else 0


def fixed_point(shape: dict, pt: tuple[float, float]) -> list[float]:
    """The attachment point as fractions of the shape's width and height (0..1 each)."""
    w, h = shape["width"], shape["height"]
    # A zero-size side has no extent; its centre is the only point on it.
    return [round((pt[0] - shape["x"]) / w, 4) if w else 0.5,
            round((pt[1] - shape["y"]) / h, 4) if h else 0.5]


def binding(shape: dict, side: str, pt: tuple[float, float]) -> dict:
    return {"elementId": shape["id"], "focus": focus(shape, side, pt), "gap": 1,
            "fixedPoint": fixed_point(shape, pt), "mode": "orbit"}


def unlist(shape: dict | None, arrow_id: str) -> None:
    """Remove an arrow from a shape's boundElements (when the arrow is rebound elsewhere)."""
    if shape and shape.get("boundElements"):
        shape["boundElements"] = [b for b in shape["boundElements"] if b.get("id") != arrow_id] or None


def new_arrow(arrow_id: str, link: dict) -> dict:
    n = zlib.crc32(arrow_id.encode()) % 900000 + 100000
    return {
        "type": "arrow", "id": arrow_id, "x": 0, "y": 0, "width": 0, "height": 0, "angle": 0,
        "strokeColor": link.get("color", "#1e3a5f"), "backgroundColor": "transparent",
        "fillStyle": "solid", "strokeWidth": 2,
        "strokeStyle": "dashed" if link.get("dashed") else "solid", "roughness": 0,
        "opacity": 100, "groupIds": [], "frameId": None, "roundness": None,
        "seed": n, "version": 1, "versionNonce": n + 1, "isDeleted": False,
        "boundElements": None, "updated": 1, "link": None, "locked": False,
        "points": [[0, 0], [1, 0]], "lastCommittedPoint": None,
        "startBinding": None, "endBinding": None, "startArrowhead": None,
        "endArrowhead": None if link.get("head") == "none" else "arrow",
    }


def _shape(elements: dict[str, dict], aid: str, sid: str | None) -> dict:
    shape = elements.get(sid) if sid else None
    if shape is None or shape.get("isDeleted"):
        raise SpecError(f"{aid}: shape '{sid}' not found in the diagram")
    if shape.get("type") in NOT_A_SHAPE:
        raise SpecError(f"{aid}: '{sid}' is a {shape['type']}, not a shape an arrow can bind to")
    if shape.get("angle"):
        raise SpecError(f"{aid}: '{sid}' is rotated; rotated shapes are not supported")
    return shape


def bind(elements: dict[str, dict], diagram: dict, link: dict) -> None:
    """Create or rebind one arrow. Raises SpecError and changes nothing when the link is bad."""
    aid = link.get("arrow")
    if not aid:
        raise SpecError(f"a link has no 'arrow' id: {link}")
    s, t = _shape(elements, aid, link.get("from")), _shape(elements, aid, link.get("to"))
    ss, ts = link.get("from_side", "r"), link.get("to_side", "l")
    if ss not in SIDES or ts not in SIDES:
        raise SpecError(f"{aid}: sides must be one of l, r, t, b")
    p0 = edge_point(s, ss, link.get("from_at"))
    p1 = edge_point(t, ts, link.get("to_at"))

    arrow = elements.get(aid)
    if arrow is not None and arrow.get("type") != "arrow":
        raise SpecError(f"{aid}: that id is a {arrow.get('type')}, not an arrow")
    if arrow is not None and arrow.get("isDeleted"):
        diagram["elements"].remove(arrow)   # a deleted arrow is replaced, not revived
        arrow = None
    if arrow is not None:
        # Rebinding an existing arrow: the shapes it leaves must stop listing it.
        for end in ("startBinding", "endBinding"):
            old = (arrow.get(end) or {}).get("elementId")
            if old not in (s["id"], t["id"]):
                unlist(elements.get(old), aid)
        # Geometry is recomputed as a plain, unrotated arrow.
        arrow.update(angle=0, elbowed=False)
        arrow.pop("fixedSegments", None)
    else:
        arrow = new_arrow(aid, link)
        diagram["elements"].append(arrow)
        elements[aid] = arrow
    pts = [[0, 0]] + [[x - p0[0], y - p0[1]] for x, y in link.get("via", [])] \
        + [[p1[0] - p0[0], p1[1] - p0[1]]]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    arrow.update(x=p0[0], y=p0[1], points=pts, width=max(xs) - min(xs), height=max(ys) - min(ys))
    arrow["startBinding"] = binding(s, ss, p0)
    arrow["endBinding"] = binding(t, ts, p1)
    for shape in (s, t):
        bound = shape.get("boundElements") or []
        if not any(b.get("id") == aid for b in bound):
            bound.append({"id": aid, "type": "arrow"})
        shape["boundElements"] = bound


def problems(diagram: dict) -> list[str]:
    """Every reason an arrow would not stay attached in Excalidraw, one line each."""
    live = {e["id"]: e for e in diagram["elements"] if not e.get("isDeleted")}
    found = []
    for e in live.values():
        if e.get("type") != "arrow":
            continue
        # A deliberately unbound arrow (a callout, a sequence message) is marked free.
        if (e.get("customData") or {}).get("free"):
            continue
        for end in ("startBinding", "endBinding"):
            b = e.get(end)
            target = live.get((b or {}).get("elementId"))
            if not b:
                found.append(f"{e['id']}: {end} is empty")
            elif target is None:
                found.append(f"{e['id']}: {end} points to missing '{b.get('elementId')}'")
            else:
                if not any(x.get("id") == e["id"] for x in target.get("boundElements") or []):
                    found.append(f"{e['id']}: '{target['id']}' does not list it in boundElements")
                if "fixedPoint" not in b:
                    found.append(f"{e['id']}: {end} has no fixedPoint, so current Excalidraw "
                                 "may move this end on the first drag")
    return found


def upgrade(diagram: dict) -> int:
    """Give existing bindings what current Excalidraw needs, without moving any arrow.

    Adds `fixedPoint` (from where the end is now, clamped to the shape) and `mode`, and lists the
    arrow in the target's boundElements. Returns how many arrow ends were changed.
    """
    live = {e["id"]: e for e in diagram["elements"] if not e.get("isDeleted")}
    changed = 0
    for e in live.values():
        if e.get("type") != "arrow" or not e.get("points"):
            continue
        ends = {"startBinding": (e["x"], e["y"]),
                "endBinding": (e["x"] + e["points"][-1][0], e["y"] + e["points"][-1][1])}
        for end, pt in ends.items():
            b = e.get(end)
            target = live.get((b or {}).get("elementId"))
            if not b or target is None:
                continue
            touched = False
            if "fixedPoint" not in b:
                b["fixedPoint"] = [min(1.0, max(0.0, v)) for v in fixed_point(target, pt)]
                b.setdefault("mode", "orbit")
                touched = True
            bound = target.get("boundElements") or []
            if not any(x.get("id") == e["id"] for x in bound):
                target["boundElements"] = bound + [{"id": e["id"], "type": "arrow"}]
                touched = True
            changed += touched
    return changed


def check(diagram: dict) -> int:
    found = problems(diagram)
    for line in found:
        print(line)
    print(f"{len(found)} problem(s)" if found else "all arrows are bound")
    return 1 if found else 0


def load_spec(spec: str) -> list[dict]:
    """Inline JSON (starts with '[') or a path to a JSON file; decided by content, not by probing."""
    raw = spec if spec.lstrip().startswith("[") else Path(spec).read_text(encoding="utf-8")
    links = json.loads(raw)
    if not isinstance(links, list):
        raise SpecError("the spec must be a JSON list of links")
    return links


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("diagram", type=Path)
    ap.add_argument("--spec", help="JSON list of links (starting with '['), or a path to a JSON file")
    ap.add_argument("--check", action="store_true", help="only report arrows that would not stay attached")
    ap.add_argument("--upgrade", action="store_true",
                    help="add fixedPoint and boundElements to existing bindings, moving nothing")
    a = ap.parse_args(argv)
    diagram = json.loads(a.diagram.read_text(encoding="utf-8"))
    if a.check:
        return check(diagram)
    if a.upgrade:
        n = upgrade(diagram)
        a.diagram.write_text(json.dumps(diagram, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"upgraded {n} arrow end(s) in {a.diagram}")
        return check(diagram)
    if not a.spec:
        print("ERROR: give --spec or --check", file=sys.stderr)
        return 2
    try:
        links = load_spec(a.spec)
        elements = {e["id"]: e for e in diagram["elements"]}
        for link in links:
            bind(elements, diagram, link)
    except (SpecError, OSError, json.JSONDecodeError) as err:
        print(f"ERROR: {err}; the diagram was not written", file=sys.stderr)
        return 2
    a.diagram.write_text(json.dumps(diagram, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"bound {len(links)} arrow(s) in {a.diagram}")
    return check(diagram)


if __name__ == "__main__":
    sys.exit(main())
