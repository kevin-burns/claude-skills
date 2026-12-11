"""Tests for scripts/bind_arrows.py: arrows end on shape edges and are bound both ways."""
import bind_arrows as ba


def _box(box_id, x, y, w=160, h=80):
    return {"type": "rectangle", "id": box_id, "x": x, "y": y, "width": w, "height": h,
            "isDeleted": False, "boundElements": None}


def _diagram(*boxes):
    return {"elements": list(boxes)}


def _bind(diagram, link):
    ba.bind({e["id"]: e for e in diagram["elements"]}, diagram, link)
    return {e["id"]: e for e in diagram["elements"]}


def test_creates_a_straight_bound_arrow_between_aligned_boxes():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    el = _bind(d, {"arrow": "ab", "from": "A", "to": "B"})
    arrow = el["ab"]
    assert (arrow["x"], arrow["y"]) == (160, 40)              # right edge of A, centre height
    assert arrow["points"][-1] == [140, 0]                    # left edge of B, same height
    assert arrow["startBinding"]["elementId"] == "A"
    assert arrow["endBinding"]["elementId"] == "B"
    assert arrow["startBinding"]["focus"] == 0 == arrow["endBinding"]["focus"]


def test_both_shapes_list_the_arrow_and_rebinding_adds_no_duplicate():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    link = {"arrow": "ab", "from": "A", "to": "B"}
    _bind(d, link)
    el = _bind(d, link)
    assert el["A"]["boundElements"] == [{"id": "ab", "type": "arrow"}]
    assert el["B"]["boundElements"] == [{"id": "ab", "type": "arrow"}]
    assert sum(e["id"] == "ab" for e in d["elements"]) == 1


def test_explicit_coordinate_is_stored_as_focus():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    el = _bind(d, {"arrow": "ab", "from": "A", "to": "B", "from_at": 20, "to_at": 20})
    assert el["ab"]["startBinding"]["focus"] == -0.5          # 20 is halfway up the upper half


def test_elbow_waypoints_are_kept_and_bbox_covers_them():
    d = _diagram(_box("A", 0, 0), _box("C", 300, 200))
    el = _bind(d, {"arrow": "ac", "from": "A", "from_side": "b", "to": "C", "to_side": "l",
                   "via": [[80, 240]]})
    assert el["ac"]["points"] == [[0, 0], [0, 160], [220, 160]]
    assert (el["ac"]["width"], el["ac"]["height"]) == (220, 160)


def test_check_reports_unbound_arrows_only():
    bound = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    _bind(bound, {"arrow": "ab", "from": "A", "to": "B"})
    assert ba.check(bound) == 0
    loose = {"elements": [{"type": "arrow", "id": "x", "isDeleted": False,
                           "startBinding": None, "endBinding": None}]}
    assert ba.check(loose) == 1


def test_zero_size_shape_gets_focus_zero_instead_of_crashing():
    d = _diagram({"type": "text", "id": "T", "x": 0, "y": 0, "width": 120, "height": 0,
                  "isDeleted": False, "boundElements": None}, _box("B", 300, 0))
    el = _bind(d, {"arrow": "tb", "from": "T", "to": "B", "from_at": 10})
    assert el["tb"]["startBinding"]["focus"] == 0


def test_check_skips_an_arrow_marked_free():
    free = {"elements": [{"type": "arrow", "id": "note", "isDeleted": False,
                          "startBinding": None, "endBinding": None,
                          "customData": {"free": True}}]}
    assert ba.check(free) == 0
