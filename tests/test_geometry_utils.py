"""Closed-loop unit tests for `src.geometry_utils` verified against `src.checker`."""

import math
import unittest

from src.checker import check_solution
from src.geometry_utils import (
    SheetCollisionIndex,
    build_placement,
    fits_in_sheet,
    get_bbox,
    get_centroid,
    normalize_vertices,
    piece_concavity_ratio,
    piece_perimeter,
    prepare_rotated_piece,
    transform_vertices,
)
from src.io_parser import PieceSpec, ProblemInstance


class TestGeometryUtils(unittest.TestCase):
    def setUp(self) -> None:
        # Asymmetric concave L-shape
        self.l_verts = [
            (10.0, 5.0),
            (130.0, 5.0),
            (130.0, 30.0),
            (35.0, 30.0),
            (35.0, 115.0),
            (10.0, 115.0),
        ]
        self.l_spec = PieceSpec(piece_id="L1", quantity=1, vertices=self.l_verts)
        self.rect_spec = PieceSpec(
            piece_id="R1",
            quantity=1,
            vertices=[(0.0, 0.0), (50.0, 0.0), (50.0, 30.0), (0.0, 30.0)],
        )
        self.circle_spec = PieceSpec(piece_id="C1", quantity=1, radius=20)

    def test_metrics_centroid_perimeter_concavity(self) -> None:
        cx, cy = get_centroid(self.rect_spec.vertices)  # type: ignore[arg-type]
        self.assertAlmostEqual(cx, 25.0, places=9)
        self.assertAlmostEqual(cy, 15.0, places=9)

        self.assertAlmostEqual(piece_perimeter(self.rect_spec), 160.0, places=9)
        self.assertAlmostEqual(
            piece_perimeter(self.circle_spec), 2.0 * math.pi * 20.0, places=9
        )

        self.assertAlmostEqual(piece_concavity_ratio(self.rect_spec), 0.0, places=9)
        self.assertEqual(piece_concavity_ratio(self.circle_spec), 0.0)
        self.assertGreater(piece_concavity_ratio(self.l_spec), 0.25)

    def test_normalization_and_sheet_bounds(self) -> None:
        rotated = transform_vertices(self.l_verts, 42.5)
        norm, _ = normalize_vertices(rotated)
        minx, miny, maxx, maxy = get_bbox(norm)
        self.assertAlmostEqual(minx, 0.0, places=12)
        self.assertAlmostEqual(miny, 0.0, places=12)
        self.assertGreater(maxx, 0.0)
        self.assertGreater(maxy, 0.0)

        rot = prepare_rotated_piece(self.l_spec, angle_deg=42.5)
        # Exact touch at (0, 0) and (L - width, W - height)
        self.assertTrue(fits_in_sheet(rot, 0.0, 0.0, 1000.0, 500.0))
        self.assertTrue(
            fits_in_sheet(rot, 1000.0 - rot.width, 500.0 - rot.height, 1000.0, 500.0)
        )
        # Slight overflow fails
        self.assertFalse(fits_in_sheet(rot, -1e-4, 0.0, 1000.0, 500.0))
        self.assertFalse(
            fits_in_sheet(rot, 1000.0 - rot.width + 1e-4, 0.0, 1000.0, 500.0)
        )

    def test_arbitrary_rotations_pass_official_checker_rigid_fit(self) -> None:
        inst = ProblemInstance(
            length=6000,
            width=1500,
            pieces=[
                PieceSpec(piece_id="L1", quantity=3, vertices=self.l_verts),
                self.circle_spec,
            ],
        )
        angles = [17.345678, 143.987654, 289.111222]
        placements = []
        for idx, ang in enumerate(angles):
            rot = prepare_rotated_piece(inst.pieces[0], angle_deg=ang)
            placements.append(build_placement(1, rot, dx=idx * 250.0, dy=10.0))
        rot_c = prepare_rotated_piece(self.circle_spec)
        placements.append(build_placement(1, rot_c, dx=900.0, dy=50.0))

        res = check_solution(inst, placements)
        self.assertTrue(res.valid, res.errors)
        self.assertEqual(res.num_sets, 1)

    def test_tight_contact_and_concave_cavity_pass_checker_1mm_gap(self) -> None:
        """Slide pieces to the exact collision threshold and verify checker accepts >= 1 mm gap."""
        large_circle = PieceSpec(piece_id="BIG_C", quantity=2, radius=400)
        inst = ProblemInstance(
            length=6000,
            width=1500,
            pieces=[self.l_spec, self.rect_spec, self.circle_spec, large_circle],
        )
        index = SheetCollisionIndex(inst.length, inst.width)

        # 1. Place L1 at origin (unrotated: cavity is x > 25, y > 25 in normalized coords)
        rot_l = prepare_rotated_piece(self.l_spec, angle_deg=0.0)
        self.assertTrue(index.can_place(rot_l, 0.0, 0.0))
        index.insert(rot_l, 0.0, 0.0)

        # 2. Place circle C1 (radius 20, width 40) INSIDE the concave cavity of L1!
        rot_c = prepare_rotated_piece(self.circle_spec)
        # At (25.5, 25.5) gap is 0.5 mm -> must be blocked
        self.assertFalse(index.can_place(rot_c, 25.5, 25.5))
        # Binary search tightest valid diagonal (t, t) inside cavity
        lo, hi = 25.5, 40.0
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if index.can_place(rot_c, mid, mid):
                hi = mid
            else:
                lo = mid
        cx_pos = hi
        self.assertTrue(index.can_place(rot_c, cx_pos, cx_pos))
        index.insert(rot_c, cx_pos, cx_pos)

        # 3. Slide rotated rectangle R1 (37 deg) tightly against L1/C1 along y = 5.0
        rot_r = prepare_rotated_piece(self.rect_spec, angle_deg=37.0)
        lo_x, hi_x = 100.0, 200.0
        for _ in range(40):
            mid = 0.5 * (lo_x + hi_x)
            if index.can_place(rot_r, mid, 5.0):
                hi_x = mid
            else:
                lo_x = mid
        rx_pos = hi_x
        self.assertTrue(index.can_place(rot_r, rx_pos, 5.0))
        index.insert(rot_r, rx_pos, 5.0)

        # 4. Slide two large circles (radius 400) tightly next to each other
        rot_big = prepare_rotated_piece(large_circle)
        index.insert(rot_big, 500.0, 100.0)
        lo_bx, hi_bx = 1299.0, 1310.0
        for _ in range(40):
            mid = 0.5 * (lo_bx + hi_bx)
            if index.can_place(rot_big, mid, 100.0):
                hi_bx = mid
            else:
                lo_bx = mid
        bx_pos = hi_bx
        self.assertTrue(index.can_place(rot_big, bx_pos, 100.0))
        index.insert(rot_big, bx_pos, 100.0)

        placements = [
            build_placement(1, rot_l, 0.0, 0.0),
            build_placement(1, rot_c, cx_pos, cx_pos),
            build_placement(1, rot_r, rx_pos, 5.0),
            build_placement(1, rot_big, 500.0, 100.0),
            build_placement(1, rot_big, bx_pos, 100.0),
        ]
        res = check_solution(inst, placements)
        self.assertTrue(res.valid, f"Checker rejected tight placement: {res.errors}")
        self.assertEqual(res.num_sets, 1)

    def test_backtracking_pop_and_invalid_half_gap(self) -> None:
        with self.assertRaises(ValueError):
            prepare_rotated_piece(self.rect_spec, half_gap=0.49)

        index = SheetCollisionIndex(500, 500)
        rot = prepare_rotated_piece(self.rect_spec)
        index.insert(rot, 0.0, 0.0)
        self.assertEqual(len(index), 1)
        self.assertFalse(index.can_place(rot, 0.0, 0.0))

        index.pop()
        self.assertEqual(len(index), 0)
        self.assertTrue(index.can_place(rot, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
