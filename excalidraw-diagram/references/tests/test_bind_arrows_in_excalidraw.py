"""End-to-end: arrows bound by bind_arrows.py stay attached when a shape is dragged in Excalidraw.

Opt-in, because it drives the live editor at excalidraw.com (a public site, no account; the
scene is put in the page's own localStorage and never uploaded):

    EXCALIDRAW_E2E=1 uv run --group dev pytest tests/test_bind_arrows_in_excalidraw.py

The second test is the negative control: the same scene without `fixedPoint` must drift, or the
first test proves nothing about this script.
"""
import copy
import json
import os

import bind_arrows as ba
import pytest

pytestmark = pytest.mark.skipif(os.environ.get("EXCALIDRAW_E2E") != "1",
                                reason="set EXCALIDRAW_E2E=1 to drive excalidraw.com")

URL = "https://excalidraw.com"


def _box(box_id, x, y):
    return {"type": "rectangle", "id": box_id, "x": x, "y": y, "width": 160, "height": 80,
            "angle": 0, "strokeColor": "#1e1e1e", "backgroundColor": "transparent",
            "fillStyle": "solid", "strokeWidth": 2, "strokeStyle": "solid", "roughness": 0,
            "opacity": 100, "groupIds": [], "frameId": None, "roundness": None, "seed": 1,
            "version": 1, "versionNonce": 2, "isDeleted": False, "boundElements": None,
            "updated": 1, "link": None, "locked": False}


def _scene():
    diagram = {"elements": [_box("A", 200, 200), _box("B", 600, 200)]}
    elements = {e["id"]: e for e in diagram["elements"]}
    # Attached a quarter of the way down both edges: the case `focus` alone got wrong.
    ba.bind(elements, diagram, {"arrow": "ab", "from": "A", "to": "B", "from_at": 220, "to_at": 220})
    return diagram["elements"]


def _drag(elements, grab, dy):
    """Load the scene, drag the shape whose top edge is at `grab` by dy, return the saved scene."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        # Seed the scene before the editor's own scripts run: set after load, a first visit
        # saves its empty scene over it.
        page.add_init_script(
            "localStorage.setItem('excalidraw', " + json.dumps(json.dumps(elements)) + ");"
            "localStorage.setItem('excalidraw-state', JSON.stringify({scrollX: 0, scrollY: 0, zoom: {value: 1}}));")
        page.goto(URL)
        page.wait_for_selector("canvas")
        page.wait_for_timeout(2000)
        page.mouse.move(*grab)                  # a transparent box is grabbed by its stroke
        page.mouse.down()
        for step in range(1, 6):
            page.mouse.move(grab[0], grab[1] + dy * step / 5)
        page.mouse.up()
        page.keyboard.press("Escape")
        page.wait_for_timeout(1500)             # the editor saves to localStorage after a short delay
        saved = json.loads(page.evaluate("localStorage.getItem('excalidraw')"))
        browser.close()
    by_id = {e["id"]: e for e in saved}
    assert {"A", "B", "ab"} <= set(by_id), f"scene not loaded; saved ids: {sorted(by_id)}"
    return by_id


def _ends(arrow):
    return ((arrow["x"], arrow["y"]),
            (arrow["x"] + arrow["points"][-1][0], arrow["y"] + arrow["points"][-1][1]))


def _still_bound(arrow):
    assert arrow["startBinding"]["elementId"] == "A"
    assert arrow["endBinding"]["elementId"] == "B"


def test_end_stays_a_quarter_down_when_the_end_shape_moves():
    el = _drag(_scene(), grab=(680, 200), dy=100)          # B moves to y 300..380
    assert el["B"]["y"] == 300, "the drag did not move box B"
    _still_bound(el["ab"])
    (_, start_y), (_, end_y) = _ends(el["ab"])
    assert abs(end_y - (300 + 0.25 * 80)) <= 3
    assert abs(start_y - 220) <= 3                          # the start stayed on A


def test_start_stays_a_quarter_down_when_the_start_shape_moves():
    el = _drag(_scene(), grab=(280, 200), dy=-60)          # A moves to y 140..220
    assert el["A"]["y"] == 140, "the drag did not move box A"
    _still_bound(el["ab"])
    (_, start_y), (_, end_y) = _ends(el["ab"])
    assert abs(start_y - (140 + 0.25 * 80)) <= 3
    assert abs(end_y - 220) <= 3                            # the end stayed on B


def test_negative_control_focus_alone_follows_but_to_the_wrong_place():
    elements = copy.deepcopy(_scene())
    for e in elements:
        for end in ("startBinding", "endBinding"):
            if e.get(end):
                e[end].pop("fixedPoint")
                e[end].pop("mode")
    el = _drag(elements, grab=(680, 200), dy=100)
    assert el["B"]["y"] == 300, "the drag did not move box B"
    _still_bound(el["ab"])
    _, (_, end_y) = _ends(el["ab"])
    assert end_y > 225, "the end did not follow B at all"  # it is bound, and it moved...
    assert abs(end_y - (300 + 0.25 * 80)) > 3               # ...but not to the point it was bound to
