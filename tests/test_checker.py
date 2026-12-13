"""Comprehensive unit tests for the local vector geometry checker."""

import json
import math
import tempfile
import unittest
from pathlib import Path

from src.checker import check_solution, load_placements
from src.io_parser import PieceSpec, Placement, Point, ProblemInstance


def _rotate_and_translate(
    vertices: list[Point],
    angle_deg: float,
    dx: float,
    dy: float,
    precision: int = 9,
) -> list[Point]:
    rad = math.radians(angle_deg)
    c = math.cos(rad)
    s = math.sin(rad)
    return [
        (
            round(c * x - s * y + dx, precision),
            round(s * x + c * y + dy, precision),
        )
        for x, y in vertices
    ]


class TestChecker(unittest.TestCase):
    def setUp(self) -> None:
        self.r1_verts = [(0.0, 0.0), (60.0, 0.0), (60.0, 80.0), (0.0, 80.0)]
        self.instance = ProblemInstance(
            length=6000,
            width=1500,
            pieces=[
                PieceSpec(piece_id="R1", quantity=2, vertices=self.r1_verts),
                PieceSpec(piece_id="C1", quantity=1, radius=50),
            ],
        )

    def test_official_example_n1_and_n2(self) -> None:
        set1 = [
            Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
            Placement(set_id=1, piece_id="R1", vertices=[(180, 0), (180, 60), (100, 60), (100, 0)]),
            Placement(set_id=1, piece_id="C1", center=(260, 50)),
        ]
        res1 = check_solution(self.instance, set1)
        self.assertTrue(res1.valid, res1.errors)
        self.assertEqual(res1.num_sets, 1)

        set2 = [
            Placement(set_id=2, piece_id="R1", vertices=[(400, 0), (460, 0), (460, 80), (400, 80)]),
            Placement(set_id=2, piece_id="R1", vertices=[(580, 0), (580, 60), (500, 60), (500, 0)]),
            Placement(set_id=2, piece_id="C1", center=(660, 50)),
        ]
        res2 = check_solution(self.instance, set1 + set2)
        self.assertTrue(res2.valid, res2.errors)
        self.assertEqual(res2.num_sets, 2)

    def test_arbitrary_angle_with_9_decimals(self) -> None:
        p1 = _rotate_and_translate(self.r1_verts, 37.123456, 100.0, 100.0, precision=9)
        p2 = _rotate_and_translate(self.r1_verts, 143.5, 300.0, 100.0, precision=9)
        placements = [
            Placement(set_id=1, piece_id="R1", vertices=p1),
            Placement(set_id=1, piece_id="R1", vertices=p2),
            Placement(set_id=1, piece_id="C1", center=(500.0, 100.0)),
        ]
        res = check_solution(self.instance, placements)
        self.assertTrue(res.valid, res.errors)
        self.assertEqual(res.num_sets, 1)

    def test_reject_reflection_and_scaling(self) -> None:
        # Reflection of an asymmetric L-shape (rectangles are symmetric so test with L-shape)
        l_verts = [(0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (20.0, 20.0), (20.0, 80.0), (0.0, 80.0)]
        inst = ProblemInstance(
            length=1000,
            width=1000,
            pieces=[PieceSpec(piece_id="L1", quantity=1, vertices=l_verts)],
        )
        # Mirror across x-axis then shift up, keeping CCW order
        mirrored = [(0.0, 80.0), (0.0, 0.0), (20.0, 0.0), (20.0, 60.0), (100.0, 60.0), (100.0, 80.0)]
        res_mirror = check_solution(inst, [Placement(set_id=1, piece_id="L1", vertices=mirrored)])
        self.assertFalse(res_mirror.valid)
        self.assertEqual(res_mirror.num_sets, 0)

        # Scaling by 1.001x
        scaled = [(x * 1.001, y * 1.001) for x, y in l_verts]
        res_scale = check_solution(inst, [Placement(set_id=1, piece_id="L1", vertices=scaled)])
        self.assertFalse(res_scale.valid)
        self.assertEqual(res_scale.num_sets, 0)

    def test_sheet_bounds_touch_vs_overflow(self) -> None:
        inst = ProblemInstance(
            length=200,
            width=200,
            pieces=[
                PieceSpec(piece_id="R1", quantity=1, vertices=self.r1_verts),
                PieceSpec(piece_id="C1", quantity=1, radius=50),
            ],
        )
        # Touching right & top edges is valid
        ok = [
            Placement(set_id=1, piece_id="R1", vertices=[(140, 120), (200, 120), (200, 200), (140, 200)]),
            Placement(set_id=1, piece_id="C1", center=(50, 50)),
        ]
        self.assertTrue(check_solution(inst, ok).valid)

        # Overflow by 0.01 mm fails
        bad = [
            Placement(set_id=1, piece_id="R1", vertices=[(140.01, 120), (200.01, 120), (200.01, 200), (140.01, 200)]),
            Placement(set_id=1, piece_id="C1", center=(50, 50)),
        ]
        self.assertFalse(check_solution(inst, bad).valid)

    def test_gap_exact_1mm_vs_violation(self) -> None:
        inst = ProblemInstance(
            length=500,
            width=500,
            pieces=[PieceSpec(piece_id="R1", quantity=2, vertices=self.r1_verts)],
        )
        # Exact 1.0 mm gap (60 + 1 = 61)
        ok = [
            Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
            Placement(set_id=1, piece_id="R1", vertices=[(61, 0), (121, 0), (121, 80), (61, 80)]),
        ]
        self.assertTrue(check_solution(inst, ok).valid)

        # 0.999 mm gap fails
        bad = [
            Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
            Placement(set_id=1, piece_id="R1", vertices=[(60.999, 0), (120.999, 0), (120.999, 80), (60.999, 80)]),
        ]
        self.assertFalse(check_solution(inst, bad).valid)

    def test_concave_polygon_nesting_inside_cavity(self) -> None:
        # L-shape with inner cavity x >= 20, y >= 20
        l_verts = [(0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (20.0, 20.0), (20.0, 100.0), (0.0, 100.0)]
        inst = ProblemInstance(
            length=500,
            width=500,
            pieces=[
                PieceSpec(piece_id="L1", quantity=1, vertices=l_verts),
                PieceSpec(piece_id="C1", quantity=1, radius=20),
            ],
        )
        # Circle radius 20 at (41, 41) has exact distance 1.0 mm from x=20 and y=20
        ok = [
            Placement(set_id=1, piece_id="L1", vertices=l_verts),
            Placement(set_id=1, piece_id="C1", center=(41.0, 41.0)),
        ]
        self.assertTrue(check_solution(inst, ok).valid)

        # Circle at (40.5, 41.0) violates 1 mm gap
        bad = [
            Placement(set_id=1, piece_id="L1", vertices=l_verts),
            Placement(set_id=1, piece_id="C1", center=(40.5, 41.0)),
        ]
        self.assertFalse(check_solution(inst, bad).valid)

    def test_incomplete_set_rejected(self) -> None:
        incomplete = [
            Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
            Placement(set_id=1, piece_id="C1", center=(260, 50)),
        ]
        res = check_solution(self.instance, incomplete)
        self.assertFalse(res.valid)
        self.assertEqual(res.num_sets, 0)

    def test_circle_circle_gap(self) -> None:
        inst = ProblemInstance(
            length=500,
            width=500,
            pieces=[PieceSpec(piece_id="C1", quantity=2, radius=50)],
        )
        # Centers 101 mm apart => gap = 101 - 50 - 50 = 1.0 mm (valid)
        ok = [
            Placement(set_id=1, piece_id="C1", center=(50.0, 50.0)),
            Placement(set_id=1, piece_id="C1", center=(151.0, 50.0)),
        ]
        self.assertTrue(check_solution(inst, ok).valid)

        # Centers 100.999 mm apart => gap = 0.999 mm (invalid)
        bad = [
            Placement(set_id=1, piece_id="C1", center=(50.0, 50.0)),
            Placement(set_id=1, piece_id="C1", center=(150.999, 50.0)),
        ]
        self.assertFalse(check_solution(inst, bad).valid)

    def test_circle_out_of_bounds(self) -> None:
        inst = ProblemInstance(
            length=200,
            width=200,
            pieces=[PieceSpec(piece_id="C1", quantity=1, radius=50)],
        )
        # Touching right & top edges (150, 150) is valid
        ok = [Placement(set_id=1, piece_id="C1", center=(150.0, 150.0))]
        self.assertTrue(check_solution(inst, ok).valid)

        # Overflowing right edge by 0.01 mm fails
        bad = [Placement(set_id=1, piece_id="C1", center=(150.01, 150.0))]
        self.assertFalse(check_solution(inst, bad).valid)

    def test_mixed_valid_and_invalid_sets(self) -> None:
        set1_valid = [
            Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
            Placement(set_id=1, piece_id="R1", vertices=[(180, 0), (180, 60), (100, 60), (100, 0)]),
            Placement(set_id=1, piece_id="C1", center=(260, 50)),
        ]
        # Set 2 is missing one R1 piece
        set2_invalid = [
            Placement(set_id=2, piece_id="R1", vertices=[(400, 0), (460, 0), (460, 80), (400, 80)]),
            Placement(set_id=2, piece_id="C1", center=(660, 50)),
        ]
        res = check_solution(self.instance, set1_valid + set2_invalid)
        self.assertFalse(res.valid)
        self.assertEqual(res.num_sets, 1)

    def test_reject_nan_and_inf_coordinates(self) -> None:
        nan_poly = [
            Placement(
                set_id=1,
                piece_id="R1",
                vertices=[(float("nan"), 0), (60, 0), (60, 80), (0, 80)],
            ),
            Placement(set_id=1, piece_id="R1", vertices=[(180, 0), (180, 60), (100, 60), (100, 0)]),
            Placement(set_id=1, piece_id="C1", center=(260, 50)),
        ]
        res_nan = check_solution(self.instance, nan_poly)
        self.assertFalse(res_nan.valid)
        self.assertEqual(res_nan.num_sets, 0)

        inf_circle = [
            Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
            Placement(set_id=1, piece_id="R1", vertices=[(180, 0), (180, 60), (100, 60), (100, 0)]),
            Placement(set_id=1, piece_id="C1", center=(float("inf"), 50)),
        ]
        res_inf = check_solution(self.instance, inf_circle)
        self.assertFalse(res_inf.valid)
        self.assertEqual(res_inf.num_sets, 0)

    def test_load_placements_schema_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_missing = Path(tmp) / "missing.json"
            bad_missing.write_text(json.dumps({"wrong_key": []}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_placements(bad_missing)

            bad_type = Path(tmp) / "bad_type.json"
            bad_type.write_text(json.dumps({"placements": "not-a-list"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_placements(bad_type)


if __name__ == "__main__":
    unittest.main()
