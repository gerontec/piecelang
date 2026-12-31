import json
import math
from pathlib import Path

import pytest

from piecelang.catalog import CATALOG, CATALOG_DE
from piecelang.cli import apply_fixes, examine, main
from piecelang.diag import PieceError
from piecelang.facts import describe
from piecelang.intent import IntentError, check
from piecelang.kernel import compile_source
from piecelang.lang import load

ROOT = Path(__file__).parent.parent
EX = ROOT / "examples"
BLOCK = "block id=b size 60x40x20\n"


def piece(body):
    return 'piece "t" {\n' + body + "\n}\n"


def codes(body, expected=False):
    _, diags = examine(piece(body))
    return [d.code for d in diags if expected or d.expected is None]


def facts(body):
    return describe(compile_source(piece(body)))


# -- geometry against closed formulas

def test_cube_volume_matches_steinmetz():
    f = describe(compile_source((EX / "cube.piece").read_text()))
    assert f["volume_mm3"] == pytest.approx(200**3 - 2 * math.pi * 81 * 200 + 16 / 3 * 9**3, abs=0.1)
    assert [(b["ids"], b["axis"], b["at"], b["through"]) for b in f["bores"]] == [(["h2"], "x", [0, 100], True), (["h1"], "z", [0, 0], True)]


def test_counterbore_and_blind():
    f = facts(BLOCK + "hole id=h on b.top at center diameter 6 depth 15 counterbore 12x5")
    assert f["volume_mm3"] == pytest.approx(48000 - math.pi * (9 * 10 + 36 * 5), abs=0.1)
    assert [(b["diameter"], b["from"], b["to"], b["through"]) for b in f["bores"]] == [(6, 5, 15, False), (12, 15, 20, False)]


def test_countersink_volume():
    f = facts(BLOCK + "hole on b.top at center diameter 6 through countersink 12")
    assert f["volume_mm3"] == pytest.approx(48000 - math.pi * 9 * 17 - math.pi * 3 / 3 * (36 + 18 + 9), abs=0.1)


@pytest.mark.parametrize("face,axis", [("top", 2), ("bottom", 2), ("front", 1), ("back", 1), ("left", 0), ("right", 0)])
def test_offsets_are_global_on_every_face(face, axis):
    b, = facts(BLOCK + f"hole on b.{face} at (3, 5) diameter 4 depth 6")["bores"]
    centre = [0, 0, 10]
    want = [c for a, c in enumerate(centre) if a != axis]
    assert b["axis"] == "xyz"[axis] and b["at"] == [want[0] + 3, want[1] + 5]
    high = face in ("top", "back", "right")
    end = {0: (-30, 30), 1: (-20, 20), 2: (0, 20)}[axis][high]
    assert (b["to"] if high else b["from"]) == end and b["length"] == 6


@pytest.mark.parametrize("name,size", [("cube", [200, 200, 200]), ("bearing_block", [120, 80, 50]), ("flange", [160, 160, 58]), ("boxer_cylinder", [160, 160, 110]),
                                       ("boxer_crankshaft", [194, 100, 150]), ("wankel_housing", [300, 252, 80]), ("ulm_stool_side", [295, 440, 20])])
def test_bounding_box_is_exact(name, size):
    assert describe(compile_source((EX / f"{name}.piece").read_text()))["bbox"]["size"] == pytest.approx(size, abs=1e-3)


def test_views_are_upright():
    """A point lands on the sheet where the view's name says."""
    from piecelang.export import VIEWS
    import cadquery as cq
    want = {"top": lambda x, y, z: (x, y), "front": lambda x, y, z: (x, z), "right": lambda x, y, z: (y, z)}
    for name, turns in VIEWS[:3]:
        v = cq.Vertex.makeVertex(1, 2, 3)
        for axis, angle in turns:
            v = v.rotate(cq.Vector(0, 0, 0), cq.Vector(*axis), angle)
        assert v.toTuple()[:2] == pytest.approx(want[name.split()[0]](1, 2, 3))


def test_from_edges():
    b, = facts(BLOCK + "hole on b.top at 10 from left 15 from back diameter 4 through")["bores"]
    assert b["at"] == [-20, 5]


@pytest.mark.parametrize("face,probe", [("top", (0, 0, 1)), ("front", (0, -1, 0)), ("right", (1, 0, 0))])
def test_rotate_turns_first_axis_to_second(face, probe):
    # a slot turned by 30 degrees: its centre line must contain (cos30, sin30) in face axes
    from piecelang.facts import inside
    part = compile_source(piece(f"block id=b size 80x80x80\nslot on b.{face} size 40x4 depth 5 rotate 30"))
    axis = [abs(p) for p in probe].index(1)

    def at(u, v):
        q = [u, v]
        q.insert(axis, 0)
        q[2] += 40
        q[axis] += probe[axis] * 38
        return q
    c, s = 15 * math.cos(math.radians(30)), 15 * math.sin(math.radians(30))
    assert not inside(part.body, at(c, s)) and inside(part.body, at(c, -s))


def test_slot_and_pocket_volume():
    v = 48000 - facts(BLOCK + "slot on b.top size 30x10 depth 5")["volume_mm3"]
    assert v == pytest.approx(5 * (20 * 10 + math.pi * 25), abs=0.1)
    v = 48000 - facts(BLOCK + "pocket on b.top size 20x10 depth 5 corner 2")["volume_mm3"]
    assert v == pytest.approx(5 * (200 - (4 - math.pi) * 4), abs=0.1)


def test_wankel_chamber_matches_the_mazda_13b():
    # R 105, e 15, width 80: area pi (R^2 + 3 e^2); the swept volume 3 sqrt(3) e R b is the 13B's 654 cm3 per chamber
    v = 300 * 260 * 80 - facts("block id=b size 300x260x80\ntrochoid on b.top radius 105 eccentricity 15 through")["volume_mm3"]
    assert v == pytest.approx(math.pi * (105**2 + 3 * 15**2) * 80, rel=1e-4)   # the kernel integrates spline faces to about 5e-5
    assert 3 * math.sqrt(3) * 15 * 105 * 80 / 1000 == pytest.approx(654.7, abs=0.1)


def test_rounded_corners_and_shafts_are_no_bores():
    assert facts(BLOCK + "fillet b.vertical radius 5\npocket on b.top size 20x10 depth 5 corner 2\nslot on b.bottom size 30x6 depth 3")["bores"] == []
    assert facts("cylinder id=c diameter 20 height 30")["bores"] == []


def test_two_blind_holes_on_one_axis_stay_two():
    b = facts(BLOCK + "hole on b.top diameter 6 depth 5\nhole on b.bottom diameter 6 depth 5")["bores"]
    assert len(b) == 2 and not any(x["through"] for x in b)


def test_radial_hole_in_shaft():
    b, = facts("cylinder id=c diameter 20 height 30\nhole id=h on c.front at center diameter 4 through")["bores"]
    assert b["axis"] == "y" and b["through"] and b["ids"] == ["h"]


def test_loop_end_is_excluded():
    assert len(facts(BLOCK + 'for i in 0..3 {\nhole id="h{i}" on b.top at (15*i - 15, 0) diameter 4 through\n}')["bores"]) == 3


def test_thread_uses_tap_drill():
    b, = facts(BLOCK + "hole on b.top thread M8 through")["bores"]
    assert b["diameter"] == 6.8 and b["thread"] == "M8"


# -- checks: each fires on its fault and stays quiet beside it

CASES = {
    "W_BREAKOUT": ("hole on b.top at (27,0) diameter 8 through", "hole on b.top at (24,0) diameter 8 through"),
    "W_THIN_WALL": ("hole on b.top at (25.5,0) diameter 8 through", "hole on b.top at (25,0) diameter 8 through"),
    "W_DEEP_HOLE": ("hole on b.left diameter 5 through", "hole on b.left diameter 6 through"),
    "W_UNDECLARED_CROSSING": ("hole id=p on b.top diameter 6 through\nhole on b.front diameter 6 through",
                              "hole id=p on b.top diameter 6 through\nhole on b.front diameter 6 through crosses p"),
    "E_NOT_CROSSING": ("hole id=p on b.top diameter 6 through\nhole on b.front at (15,0) diameter 6 through crosses p",
                       "hole id=p on b.top diameter 6 through\nhole on b.front at (1,0) diameter 6 through crosses p"),
    "E_FEATURE_LOST": ("pocket on b.top size 20x20 through corner 3\nhole on b.top diameter 6 through",
                       "pocket on b.top size 20x20 depth 5 corner 3\nhole on b.top diameter 6 through"),
    "E_DISCONNECTED": ("block id=c size 5x5x5 at (100,0,0)", "block id=c size 5x5x5 on b.top"),
    "W_SHARP_CORNER": ("pocket on b.top size 20x20 depth 5", "process printing\npocket on b.top size 20x20 depth 5"),
    "W_DEEP_POCKET": ("pocket on b.top size 20x20 depth 17 corner 2", "pocket on b.top size 20x20 depth 16 corner 2"),
    "W_THREAD_SHORT": ("hole on b.top thread M8 depth 7", "hole on b.top thread M8 depth 8"),
    "W_UNKNOWN_MATERIAL": ("material cheese", "material brass"),
    "W_EXPECT_UNUSED": ('expect W_THIN_WALL reason "x"\nhole on b.top diameter 6 through', 'expect W_THIN_WALL reason "x"\nhole on b.top at (25.5,0) diameter 8 through'),
    "E_OFF_FACE": ("hole on b.top at (31,0) diameter 4 through", "hole on b.top at (20,0) diameter 4 through"),
    "E_EDGE_TREATMENT": ("fillet b.vertical radius 25", "fillet b.vertical radius 15"),
    "E_DUP_ID": ("hole id=b on b.top diameter 4 through", "hole id=c on b.top diameter 4 through"),
    "E_DUP_CLAUSE": ("hole on b.top diameter 4 diameter 5 through", "hole on b.top diameter 4 through"),
    "E_MISSING_CLAUSE": ("hole on b.top diameter 4", "hole on b.top diameter 4 depth 3"),
    "E_CLAUSE_CONFLICT": ("hole on b.top diameter 4 through depth 3", "hole on b.top diameter 4 through"),
    "E_NAME": ("hole on b.top diameter Q through", "let Q = 4\nhole on b.top diameter Q through"),
    "E_VALUE": ("hole on b.top diameter 0 through", "hole on b.top diameter 1/2+2 through"),
    "E_UNKNOWN_REF": ("hole on z.top diameter 4 through", "hole on b.top diameter 4 through"),
}


@pytest.mark.parametrize("code", CASES)
def test_check(code):
    bad, good = CASES[code]
    assert code in codes(BLOCK + bad)
    assert code not in codes(BLOCK + good)


def test_blocked_through_hole():
    # starts under the rib: the rib covers the mouth
    assert "E_HOLE_BLOCKED" in codes(BLOCK + "block id=rib size 10x40x10 on b.top\nhole on b.top diameter 6 through")


def test_no_wall_warning_across_air():
    # 0.5 mm beside a boss: the gap is air, not a wall
    assert "W_THIN_WALL" not in codes(BLOCK + "cylinder id=c diameter 20 height 10 on b.top\nhole on b.top at (14.5,0) diameter 8 through")


def test_thin_floor():
    assert "W_THIN_WALL" in codes(BLOCK + "hole on b.top diameter 6 depth 19.5")


def test_every_code_is_in_the_catalog():
    import re
    used = set()
    for f in (ROOT / "src/piecelang").glob("*.py"):
        used |= set(re.findall(r'"([EWI]_[A-Z_]+)"', f.read_text()))
    assert used == set(CATALOG) == set(CATALOG_DE)


# -- language

def test_span_and_spelling_fix():
    src = piece("blok id=b size 60x40x20\nhole on b.tpo diameter 4 through")
    _, (d,) = examine(src)
    assert src[slice(*d.span)] == "blok" and d.to_json(src)["line"] == 2
    fixed, log, diags = apply_fixes(src, design=False)
    assert len(log) == 2 and not diags and "b.top" in fixed


def test_design_fix_needs_permission():
    src = piece(BLOCK + CASES["W_UNDECLARED_CROSSING"][0])
    assert apply_fixes(src, False)[1] == []
    fixed, log, diags = apply_fixes(src, True)
    assert log and not diags and "crosses p" in fixed


def test_size_separator_and_units():
    m = load(piece("let A = 3\nblock id=b size (A+1)x2cm x 1in"))
    assert m.solids["b"].hi == (2, 10, 25.4)


@pytest.mark.parametrize("src", ["", "piece", 'piece "a" {', 'piece "a" {}', piece("block size 1x2"), piece("let x = 3"), piece(BLOCK + "hole on b.top at (1"), "§"])
def test_bad_text_is_a_diagnostic_not_a_crash(src):
    with pytest.raises(PieceError):
        load(src)


# -- intent

def test_intent_catches_a_shifted_hole():
    intent = json.loads((EX / "cube.intent.json").read_text())
    src = (EX / "cube.piece").read_text()
    assert all(c["ok"] for c in check(describe(compile_source(src)), intent))
    moved = src.replace("cube.right at center", "cube.right at (0, 5)")
    bad = [c for c in check(describe(compile_source(moved)), intent) if not c["ok"]]
    assert [c["check"] for c in bad] == ["bores[1]"] and "105" in bad[0]["measured"]


@pytest.mark.parametrize("bad", [{}, {"boxx": 1}, {"bores": [{"axis": "z"}]}, {"solids": "one"}])
def test_bad_intent_is_refused(bad):
    with pytest.raises(IntentError):
        check(facts(BLOCK), bad)


# -- command line

def test_cli_exit_codes(tmp_path, capsys):
    cube, intent = str(EX / "cube.piece"), str(EX / "cube.intent.json")
    assert main(["validate", cube, "--intent", intent, "--strict"]) == 0
    small = tmp_path / "small.piece"
    small.write_text((EX / "cube.piece").read_text().replace("A = 200", "A = 190"))
    assert main(["validate", str(small), "--intent", intent]) == 2
    assert main(["score", str(small), "--intent", intent]) == 0
    assert main(["lint", str(EX / "broken.piece")]) == 0
    assert main(["lint", str(EX / "broken.piece"), "--strict"]) == 2
    assert main(["lint", str(tmp_path / "none.piece")]) == 1
    assert main(["nonsense"]) == 3
    assert main(["explain", "W_THIN_WALL"]) == 0


def test_compile_is_reproducible_and_complete(tmp_path):
    for d in "ab":
        assert main(["compile", str(EX / "cube.piece"), "-o", str(tmp_path / d / "cube")]) == 0
    names = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert names == ["cube.bores.csv", "cube.facts.json", "cube.step", "cube.stl", "cube.svg"]
    for n in names:
        assert (tmp_path / "a" / n).read_bytes() == (tmp_path / "b" / n).read_bytes(), n


def test_step_reads_back_with_same_volume(tmp_path):
    import cadquery as cq
    main(["compile", str(EX / "bearing_block.piece"), "-o", str(tmp_path / "p.step")])
    back = cq.importers.importStep(str(tmp_path / "p.step")).val().Volume()
    assert back == pytest.approx(compile_source((EX / "bearing_block.piece").read_text()).body.Volume(), rel=1e-6)


def test_errors_write_no_file(tmp_path):
    p = tmp_path / "bad.piece"
    p.write_text(piece(BLOCK + CASES["E_DISCONNECTED"][0]))
    assert main(["compile", str(p), "-o", str(tmp_path / "bad.step")]) == 2
    assert not (tmp_path / "bad.step").exists()


def test_impact(capsys):
    assert main(["impact", str(EX / "cube.piece"), "--set", "D=20", "--json"]) == 0
    r = json.loads(capsys.readouterr().out)
    assert r["changed"]["bore h1.diameter"] == [18, 20] and "bbox.max" in r["held"]


@pytest.mark.parametrize("name", ["cube", "bearing_block", "flange", "leonardo_cage", "boxer_cylinder", "boxer_crankshaft", "wankel_housing", "ulm_stool_side"])
def test_examples_are_clean(name):
    _, diags = examine((EX / f"{name}.piece").read_text())
    assert [d.message for d in diags if d.expected is None] == []


def test_spec_example_and_starter_are_clean():
    import re
    from piecelang.cli import STARTER
    blocks = [re.findall(r"```piece\n(.*?)```", (ROOT / "src/piecelang" / n).read_text(), re.S) for n in ("spec.llm.md", "spec.de.md")]
    assert blocks[0] and blocks[0] == blocks[1]      # both languages show the same code
    for src in (*blocks[0], STARTER):
        _, diags = examine(src)
        assert [d.message for d in diags if d.expected is None] == []
