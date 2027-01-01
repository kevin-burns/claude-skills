"""Tests for scripts/bind_arrows.py: arrows end on shape edges and are bound both ways."""
import json
from pathlib import Path

import bind_arrows as ba
import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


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
    el = _bind(d, {"arrow": "tb", "from": "T", "to": "B"})
    assert el["tb"]["startBinding"]["focus"] == 0


def test_check_skips_an_arrow_marked_free():
    free = {"elements": [{"type": "arrow", "id": "note", "isDeleted": False,
                          "startBinding": None, "endBinding": None,
                          "customData": {"free": True}}]}
    assert ba.check(free) == 0


def test_binding_carries_fixed_point_for_current_excalidraw():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    el = _bind(d, {"arrow": "ab", "from": "A", "to": "B", "from_at": 20, "to_at": 20})
    assert el["ab"]["startBinding"]["fixedPoint"] == [1.0, 0.25]   # right edge, a quarter down
    assert el["ab"]["endBinding"]["fixedPoint"] == [0.0, 0.25]     # left edge, a quarter down
    assert el["ab"]["startBinding"]["mode"] == "orbit"


def test_zero_size_shape_gets_the_centre_as_fixed_point():
    d = _diagram({"type": "text", "id": "T", "x": 0, "y": 0, "width": 120, "height": 0,
                  "isDeleted": False, "boundElements": None}, _box("B", 300, 0))
    el = _bind(d, {"arrow": "tb", "from": "T", "to": "B"})
    assert el["tb"]["startBinding"]["fixedPoint"] == [1.0, 0.5]


def test_rebinding_an_arrow_removes_it_from_the_shape_it_left():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0), _box("C", 300, 200))
    _bind(d, {"arrow": "ax", "from": "A", "to": "B"})
    el = _bind(d, {"arrow": "ax", "from": "A", "to": "C"})
    assert not el["B"]["boundElements"]
    assert el["C"]["boundElements"] == [{"id": "ax", "type": "arrow"}]
    assert el["A"]["boundElements"] == [{"id": "ax", "type": "arrow"}]


def _shape(kind, shape_id, x, y, w=160, h=80, **extra):
    return {**_box(shape_id, x, y, w, h), "type": kind, **extra}


@pytest.mark.parametrize("from_side,to_side,b_at,start,end", [
    ("r", "l", (300, 0), (160, 40), (300, 40)),      # left to right
    ("l", "r", (-300, 0), (0, 40), (-140, 40)),      # right to left: negative points
    ("b", "t", (0, 200), (80, 80), (80, 200)),       # top to bottom
    ("t", "b", (0, -200), (80, 0), (80, -120)),      # bottom to top
])
def test_every_side_pair_lands_on_the_named_edges(from_side, to_side, b_at, start, end):
    d = _diagram(_box("A", 0, 0), _box("B", *b_at))
    el = _bind(d, {"arrow": "ab", "from": "A", "to": "B", "from_side": from_side, "to_side": to_side})
    arrow = el["ab"]
    assert (arrow["x"], arrow["y"]) == start
    assert (arrow["x"] + arrow["points"][-1][0], arrow["y"] + arrow["points"][-1][1]) == end


def test_off_centre_end_sits_on_an_ellipse_outline_not_its_box():
    d = _diagram(_box("A", 0, 0), _shape("ellipse", "E", 300, 0))
    el = _bind(d, {"arrow": "ae", "from": "A", "to": "E", "to_at": 10})
    end_x = el["ae"]["x"] + el["ae"]["points"][-1][0]
    # ellipse centre (380, 40), radii 80 and 40: at y=10, x = 380 - 80*sqrt(1 - 0.75^2)
    assert abs(end_x - (380 - 80 * (1 - 0.75 ** 2) ** 0.5)) < 0.01


def test_off_centre_end_sits_on_a_diamond_outline_not_its_box():
    d = _diagram(_box("A", 0, 0), _shape("diamond", "D", 300, 0))
    el = _bind(d, {"arrow": "ad", "from": "A", "to": "D", "to_at": 10})
    end_x = el["ad"]["x"] + el["ad"]["points"][-1][0]
    assert end_x == 300 + 80 * 0.75                   # a quarter of the way to the tip is 75% inset


@pytest.mark.parametrize("link,why", [
    ({"arrow": "ab", "from": "A", "to": "B", "from_at": 500}, "outside its r edge"),
    ({"arrow": "ab", "from": "A", "to": "R"}, "rotated"),
    ({"arrow": "ab", "from": "A", "to": "L"}, "is a line"),
    ({"arrow": "ab", "from": "A", "to": "GONE"}, "not found"),
    ({"arrow": "A", "from": "A", "to": "B"}, "not an arrow"),
    ({"from": "A", "to": "B"}, "no 'arrow' id"),
])
def test_bad_links_are_refused_and_change_nothing(link, why):
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0), _shape("rectangle", "R", 0, 300, angle=0.5),
                 {"type": "line", "id": "L", "x": 0, "y": 500, "width": 100, "height": 0,
                  "isDeleted": False, "points": [[0, 0], [100, 0]]},
                 _shape("rectangle", "GONE", 600, 0, isDeleted=True))
    before = json.dumps(d, sort_keys=True)
    with pytest.raises(ba.SpecError, match=why):
        _bind(d, link)
    assert json.dumps(d, sort_keys=True) == before


def test_a_deleted_arrow_id_is_replaced_by_a_live_arrow():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0),
                 {"type": "arrow", "id": "ab", "isDeleted": True, "x": 0, "y": 0, "points": [[0, 0]]})
    el = _bind(d, {"arrow": "ab", "from": "A", "to": "B"})
    assert el["ab"]["isDeleted"] is False
    assert sum(e["id"] == "ab" for e in d["elements"]) == 1


def test_rebinding_resets_rotation_and_elbow_state():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    _bind(d, {"arrow": "ab", "from": "A", "to": "B"})
    arrow = next(e for e in d["elements"] if e["id"] == "ab")
    arrow.update(angle=1.0, elbowed=True, fixedSegments=[{"index": 1}])
    el = _bind(d, {"arrow": "ab", "from": "A", "to": "B"})
    assert el["ab"]["angle"] == 0 and el["ab"]["elbowed"] is False and "fixedSegments" not in el["ab"]


def test_check_reports_a_shape_that_does_not_list_its_arrow():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    _bind(d, {"arrow": "ab", "from": "A", "to": "B"})
    next(e for e in d["elements"] if e["id"] == "B")["boundElements"] = None
    assert ba.problems(d) == ["ab: 'B' does not list it in boundElements"]


def test_check_reports_a_binding_without_fixed_point():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    _bind(d, {"arrow": "ab", "from": "A", "to": "B"})
    next(e for e in d["elements"] if e["id"] == "ab")["endBinding"].pop("fixedPoint")
    assert len(ba.problems(d)) == 1 and "no fixedPoint" in ba.problems(d)[0]


def test_check_reports_a_binding_to_a_deleted_shape():
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0))
    _bind(d, {"arrow": "ab", "from": "A", "to": "B"})
    next(e for e in d["elements"] if e["id"] == "B")["isDeleted"] = True
    assert ba.problems(d) == ["ab: endBinding points to missing 'B'"]


def test_shipped_examples_pass_the_check():
    for path in sorted(EXAMPLES.glob("*.excalidraw")):
        assert ba.problems(json.loads(path.read_text(encoding="utf-8"))) == [], path.name


def _write(tmp_path, diagram):
    path = tmp_path / "d.excalidraw"
    path.write_text(json.dumps(diagram), encoding="utf-8")
    return path


def test_cli_accepts_a_long_inline_spec(tmp_path):
    shapes = [_box(f"S{i}", i * 300, 0) for i in range(9)]
    path = _write(tmp_path, _diagram(*shapes))
    links = [{"arrow": f"arrow-number-{i}", "from": f"S{i}", "to": f"S{i + 1}"} for i in range(8)]
    spec = json.dumps(links)
    assert len(spec) > 300                            # past the old filename-length crash
    assert ba.main([str(path), "--spec", spec]) == 0
    assert ba.main([str(path), "--check"]) == 0


def test_cli_reads_a_spec_file(tmp_path):
    path = _write(tmp_path, _diagram(_box("A", 0, 0), _box("B", 300, 0)))
    spec = tmp_path / "links.json"
    spec.write_text(json.dumps([{"arrow": "ab", "from": "A", "to": "B"}]), encoding="utf-8")
    assert ba.main([str(path), "--spec", str(spec)]) == 0


def test_cli_bad_spec_exits_2_and_leaves_the_file_alone(tmp_path):
    path = _write(tmp_path, _diagram(_box("A", 0, 0)))
    before = path.read_text(encoding="utf-8")
    assert ba.main([str(path), "--spec", '[{"arrow": "x", "from": "A", "to": "NOPE"}]']) == 2
    assert path.read_text(encoding="utf-8") == before


def test_cli_exit_code_is_1_when_other_arrows_remain_unbound(tmp_path):
    loose = {"type": "arrow", "id": "loose", "isDeleted": False, "startBinding": None, "endBinding": None}
    path = _write(tmp_path, _diagram(_box("A", 0, 0), _box("B", 300, 0), loose))
    assert ba.main([str(path), "--spec", '[{"arrow": "ab", "from": "A", "to": "B"}]']) == 1


def test_upgrade_adds_fixed_point_from_where_the_end_is_and_moves_nothing():
    legacy = {"type": "arrow", "id": "ab", "isDeleted": False, "x": 160, "y": 20,
              "points": [[0, 0], [140, 0]],
              "startBinding": {"elementId": "A", "focus": 0, "gap": 2},
              "endBinding": {"elementId": "B", "focus": 0, "gap": 2}}
    d = _diagram(_box("A", 0, 0), _box("B", 300, 0), legacy)
    assert ba.problems(d)                             # focus-only, and neither box lists it
    before = (legacy["x"], legacy["y"], [p[:] for p in legacy["points"]])
    assert ba.upgrade(d) == 2
    assert (legacy["x"], legacy["y"], legacy["points"]) == before
    assert legacy["startBinding"]["fixedPoint"] == [1.0, 0.25]
    assert legacy["endBinding"]["fixedPoint"] == [0.0, 0.25]
    assert ba.problems(d) == []
    assert ba.upgrade(d) == 0                         # idempotent
