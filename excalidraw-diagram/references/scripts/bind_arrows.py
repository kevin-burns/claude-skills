"""Create or fix Excalidraw arrows so they are bound to the shapes they connect.

A hand-written arrow is just a line near two boxes: move a box in Excalidraw and the
arrow stays behind. This script puts each arrow's ends exactly on a shape edge and
writes `startBinding` / `endBinding` on the arrow and `boundElements` on both shapes,
so the diagram stays connected when edited.

Usage (stdlib only):
    python3 bind_arrows.py <diagram.excalidraw> --spec links.json
    python3 bind_arrows.py <diagram.excalidraw> --spec '[{"arrow":"a1","from":"A","to":"B"}]'
    python3 bind_arrows.py <diagram.excalidraw> --check      # list unbound arrows; skips "customData": {"free": true}

Each link in the spec:
    arrow        id of the arrow (created when missing, otherwise its geometry is replaced)
    from, to     ids of the start and end shapes
    from_side    l | r | t | b   edge of the start shape (default r)
    to_side      l | r | t | b   edge of the end shape   (default l)
    from_at      optional coordinate along that edge: y for l/r, x for t/b (default: edge centre)
    to_at        same for the end
    via          optional list of [x, y] waypoints for an elbow
    color, dashed, head   style when the arrow is created (head: arrow | none)

Tip: give both ends the same `from_at`/`to_at` (and shapes whose centres line up) to get a
straight arrow. The offset from a shape's centre is stored as the binding `focus`.
"""

from __future__ import annotations

import argparse
import json
import sys
import zlib
from pathlib import Path

SIDES = {"l", "r", "t", "b"}


def edge_point(shape: dict, side: str, at: float | None) -> tuple[float, float]:
    x, y, w, h = shape["x"], shape["y"], shape["width"], shape["height"]
    if side in ("l", "r"):
        return (x if side == "l" else x + w, y + h / 2 if at is None else at)
    return (x + w / 2 if at is None else at, y if side == "t" else y + h)


def focus(shape: dict, side: str, pt: tuple[float, float]) -> float:
    """Offset of the attachment point from the edge centre, -1..1."""
    if side in ("l", "r"):
        half, offset = shape["height"] / 2, pt[1] - (shape["y"] + shape["height"] / 2)
    else:
        half, offset = shape["width"] / 2, pt[0] - (shape["x"] + shape["width"] / 2)
    # A zero-size side (a text element with height 0) has no extent to offset along.
    return round(offset / half, 3) if half else 0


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


def bind(elements: dict[str, dict], diagram: dict, link: dict) -> None:
    aid = link["arrow"]
    for key in ("from", "to"):
        if link[key] not in elements:
            sys.exit(f"ERROR: {aid}: shape '{link[key]}' not found in the diagram")
    s, t = elements[link["from"]], elements[link["to"]]
    ss, ts = link.get("from_side", "r"), link.get("to_side", "l")
    if ss not in SIDES or ts not in SIDES:
        sys.exit(f"ERROR: {aid}: sides must be one of l, r, t, b")
    p0 = edge_point(s, ss, link.get("from_at"))
    p1 = edge_point(t, ts, link.get("to_at"))

    arrow = elements.get(aid)
    if arrow is None:
        arrow = new_arrow(aid, link)
        diagram["elements"].append(arrow)
        elements[aid] = arrow
    pts = [[0, 0]] + [[x - p0[0], y - p0[1]] for x, y in link.get("via", [])] \
        + [[p1[0] - p0[0], p1[1] - p0[1]]]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    arrow.update(x=p0[0], y=p0[1], points=pts, width=max(xs) - min(xs), height=max(ys) - min(ys))
    arrow["startBinding"] = {"elementId": s["id"], "focus": focus(s, ss, p0), "gap": 1}
    arrow["endBinding"] = {"elementId": t["id"], "focus": focus(t, ts, p1), "gap": 1}
    for shape in (s, t):
        bound = shape.get("boundElements") or []
        if not any(b["id"] == aid for b in bound):
            bound.append({"id": aid, "type": "arrow"})
        shape["boundElements"] = bound


def check(diagram: dict) -> int:
    ids = {e["id"] for e in diagram["elements"] if not e.get("isDeleted")}
    bad = 0
    for e in diagram["elements"]:
        if e.get("type") != "arrow" or e.get("isDeleted"):
            continue
        # A deliberately unbound arrow (a callout) is marked "customData": {"free": true}.
        if (e.get("customData") or {}).get("free"):
            continue
        for end in ("startBinding", "endBinding"):
            b = e.get(end)
            if not b:
                print(f"{e['id']}: {end} is empty")
                bad += 1
            elif b["elementId"] not in ids:
                print(f"{e['id']}: {end} points to missing '{b['elementId']}'")
                bad += 1
    print(f"{bad} problem(s)" if bad else "all arrows are bound")
    return 1 if bad else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("diagram", type=Path)
    ap.add_argument("--spec", help="JSON list of links, or a path to a JSON file")
    ap.add_argument("--check", action="store_true", help="only report arrows that are not bound")
    a = ap.parse_args()
    diagram = json.loads(a.diagram.read_text())
    if a.check:
        sys.exit(check(diagram))
    if not a.spec:
        sys.exit("ERROR: give --spec or --check")
    raw = Path(a.spec).read_text() if Path(a.spec).is_file() else a.spec
    links = json.loads(raw)
    elements = {e["id"]: e for e in diagram["elements"]}
    for link in links:
        bind(elements, diagram, link)
    a.diagram.write_text(json.dumps(diagram, ensure_ascii=False, indent=1))
    print(f"bound {len(links)} arrow(s) in {a.diagram}")
    check(diagram)


if __name__ == "__main__":
    main()
