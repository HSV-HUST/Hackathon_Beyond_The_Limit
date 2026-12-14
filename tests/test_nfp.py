"""Unit tests for NFP math core (`convex_decompose`, `minkowski_sum_convex`) and `NfpCache`."""

import time
import unittest
from pathlib import Path

from shapely.geometry import MultiPoint, Polygon

from src.checker import check_solution, piece_area
from src.geometry_utils import SheetCollisionIndex, build_placement
from src.io_parser import PieceSpec, ProblemInstance, load_instance
from src.nfp import (
    NfpCache,
    NfpSheet,
    _is_ccw_convex,
    compute_ifp,
    convex_decompose,
    minkowski_sum_convex,
)

U_VERTS = [(0, 0), (120, 0), (120, 100), (90, 100), (90, 25), (30, 25), (30, 100), (0, 100)]
DATASET_FILE = Path("data/ITHackathon/train/set_000000.json")


class TestConvexDecompose(unittest.TestCase):
    def test_convex_input_fast_path(self) -> None:
        parts = convex_decompose([(0, 0), (40, 0), (40, 30), (0, 30)])
        self.assertEqual(len(parts), 1)
        self.assertTrue(_is_ccw_convex(parts[0]))

    def test_concave_u_shape_exact_partition(self) -> None:
        parts = convex_decompose(U_VERTS)
        self.assertGreaterEqual(len(parts), 3)
        self.assertTrue(all(_is_ccw_convex(p) for p in parts))
        total = sum(Polygon(p).area for p in parts)
        self.assertAlmostEqual(total, Polygon(U_VERTS).area, places=6)

    @unittest.skipUnless(DATASET_FILE.exists(), "dataset not cloned")
    def test_real_garment_pieces_partition(self) -> None:
        inst = load_instance(DATASET_FILE)
        for spec in inst.pieces:
            assert spec.vertices is not None
            parts = convex_decompose(spec.vertices)
            self.assertTrue(all(_is_ccw_convex(p) for p in parts), spec.piece_id)
            total = sum(Polygon(p).area for p in parts)
            self.assertAlmostEqual(
                total, Polygon(spec.vertices).area, delta=1e-6 * Polygon(spec.vertices).area
            )


class TestMinkowskiSumConvex(unittest.TestCase):
    def test_matches_brute_force_hull_across_rotations(self) -> None:
        cache = NfpCache()
        s1 = PieceSpec("P1", 1, vertices=[(0, 0), (50, 10), (40, 60), (-10, 45)])
        s2 = PieceSpec("P2", 1, vertices=[(0, 0), (30, -5), (45, 25), (20, 50), (-5, 30)])
        for ang1 in [0.0, 23.7, 117.4, 241.9]:
            for ang2 in [0.0, 61.2, 189.5, 311.8]:
                p1 = cache._transformed_convex_parts(s1, ang1)[0]
                p2 = cache._transformed_convex_parts(s2, ang2, negate=True)[0]
                ms = minkowski_sum_convex(p1, p2)
                bf = MultiPoint(
                    [(a[0] + b[0], a[1] + b[1]) for a in p1 for b in p2]
                ).convex_hull
                self.assertLess(ms.symmetric_difference(bf).area, 1e-6, (ang1, ang2))


class TestNfpCache(unittest.TestCase):
    def setUp(self) -> None:
        self.specs = {
            "U1": PieceSpec("U1", 1, vertices=U_VERTS),
            "R1": PieceSpec("R1", 1, vertices=[(0, 0), (40, 0), (40, 30), (0, 30)]),
            "C1": PieceSpec("C1", 1, radius=20),
            "C2": PieceSpec("C2", 1, radius=35),
            "BIG": PieceSpec("BIG", 1, radius=400),
        }

    def _assert_boundary_valid(self, id_a: str, ang_a: float, id_b: str, ang_b: float) -> None:
        cache = NfpCache()
        sa, sb = self.specs[id_a], self.specs[id_b]
        ra = cache.get_rotated_piece(sa, ang_a)
        rb = cache.get_rotated_piece(sb, ang_b)
        nfp = cache.get_nfp(ra, rb)
        inst = ProblemInstance(6000, 1500, [sa, sb])
        ax, ay = 1500.0, 500.0 if id_a != "BIG" and id_b != "BIG" else 600.0
        coords = list(nfp.exterior.coords)[:-1]
        step = max(1, len(coords) // 16)
        checked = 0
        for vx, vy in coords[::step]:
            bx, by = ax + vx, ay + vy
            if not (0 <= bx <= 6000 - rb.width and 0 <= by <= 1500 - rb.height):
                continue
            idx = SheetCollisionIndex(6000, 1500)
            idx.insert(ra, ax, ay)
            self.assertTrue(
                idx.can_place(rb, bx, by),
                f"Index rejected NFP boundary point for {id_a}-{id_b} at ({bx}, {by})",
            )
            res = check_solution(
                inst, [build_placement(1, ra, ax, ay), build_placement(1, rb, bx, by)]
            )
            self.assertTrue(res.valid, f"{id_a}-{id_b}: {res.errors}")
            checked += 1
        self.assertGreater(checked, 0)

    def test_poly_poly_boundary_valid(self) -> None:
        self._assert_boundary_valid("U1", 15.0, "R1", 37.0)

    def test_poly_circle_boundary_valid(self) -> None:
        self._assert_boundary_valid("U1", 0.0, "C1", 0.0)

    def test_circle_poly_boundary_valid(self) -> None:
        self._assert_boundary_valid("C1", 0.0, "U1", 45.0)

    def test_circle_circle_boundary_valid(self) -> None:
        self._assert_boundary_valid("C1", 0.0, "C2", 0.0)

    def test_large_circle_boundary_valid(self) -> None:
        self._assert_boundary_valid("BIG", 0.0, "C2", 0.0)

    def test_interior_point_is_collision(self) -> None:
        cache = NfpCache()
        ra = cache.get_rotated_piece(self.specs["R1"], 0.0)
        rb = cache.get_rotated_piece(self.specs["R1"], 0.0)
        nfp = cache.get_nfp(ra, rb)
        # Origin (identical placement) must be strictly inside the NFP
        self.assertTrue(nfp.contains(Polygon([(0, 0), (0.1, 0), (0.1, 0.1)]).centroid))

    def test_cache_hit_and_angle_normalization(self) -> None:
        cache = NfpCache()
        n1 = cache.get_nfp_for_specs(self.specs["U1"], 30.0, self.specs["R1"], 0.0)
        n2 = cache.get_nfp_for_specs(self.specs["U1"], 390.0, self.specs["R1"], 360.0)
        self.assertIs(n1, n2)
        self.assertEqual(cache.misses, 1)
        self.assertEqual(cache.hits, 1)
        self.assertEqual(len(cache), 1)
        # Circles ignore rotation in cache key
        c1 = cache.get_nfp_for_specs(self.specs["C1"], 0.0, self.specs["C2"], 0.0)
        c2 = cache.get_nfp_for_specs(self.specs["C1"], 77.0, self.specs["C2"], 12.0)
        self.assertIs(c1, c2)

    def test_invalid_parameters(self) -> None:
        with self.assertRaises(ValueError):
            NfpCache(half_gap=0.4)
        with self.assertRaises(ValueError):
            NfpCache(extra_margin=-1.0)
        with self.assertRaises(ValueError):
            NfpCache(quad_segs=2)

    @unittest.skipUnless(DATASET_FILE.exists(), "dataset not cloned")
    def test_real_dataset_cold_and_warm_timing(self) -> None:
        inst = load_instance(DATASET_FILE)
        cache = NfpCache()
        ra = cache.get_rotated_piece(inst.pieces[1], 0.0)
        rb = cache.get_rotated_piece(inst.pieces[4], 90.0)
        t0 = time.perf_counter()
        cache.get_nfp(ra, rb)
        cold = time.perf_counter() - t0
        t1 = time.perf_counter()
        cache.get_nfp(ra, rb)
        warm = time.perf_counter() - t1
        self.assertLess(cold, 2.0)
        self.assertLess(warm, 1e-3)


class TestNfpSheet(unittest.TestCase):
    def test_concave_cavity_nesting_u_shape(self) -> None:
        """NfpSheet should automatically tuck small polygon & circle inside the U-shape cavity."""
        u_spec = PieceSpec("U1", 1, vertices=U_VERTS)
        r_spec = PieceSpec("R1", 1, vertices=[(0, 0), (40, 0), (40, 30), (0, 30)])
        c_spec = PieceSpec("C1", 1, radius=15)
        inst = ProblemInstance(500, 300, [u_spec, r_spec, c_spec])

        sheet = NfpSheet(inst.length, inst.width)
        rot_u = sheet.cache.get_rotated_piece(u_spec, 0.0)
        rot_r = sheet.cache.get_rotated_piece(r_spec, 0.0)
        rot_c = sheet.cache.get_rotated_piece(c_spec, 0.0)

        p_u = sheet.find_best_position(rot_u)
        self.assertEqual(p_u, (0.0, 0.0))
        sheet.insert(rot_u, *p_u)  # type: ignore[misc]

        p_r = sheet.find_best_position(rot_r, rule="bottom_left")
        self.assertIsNotNone(p_r)
        assert p_r is not None
        # Cavity is x in [30, 90], y >= 25; R1 (40x30) must tuck INSIDE (x < 120)
        self.assertLess(p_r[0], 50.0)
        self.assertGreater(p_r[1], 25.0)
        sheet.insert(rot_r, *p_r)

        p_c = sheet.find_best_position(rot_c, rule="bottom_left")
        self.assertIsNotNone(p_c)
        assert p_c is not None
        # Circle (diameter 30) also fits inside the cavity above R1 (x < 120)
        self.assertLess(p_c[0], 90.0)
        sheet.insert(rot_c, *p_c)

        placements = [
            build_placement(1, rot_u, *p_u),  # type: ignore[misc]
            build_placement(1, rot_r, *p_r),
            build_placement(1, rot_c, *p_c),
        ]
        res = check_solution(inst, placements)
        self.assertTrue(res.valid, res.errors)
        self.assertEqual(res.num_sets, 1)

    def test_oversized_and_exact_fit_ifp(self) -> None:
        r_spec = PieceSpec("R1", 1, vertices=[(0, 0), (100, 0), (100, 50), (0, 50)])
        cache = NfpCache()
        rot = cache.get_rotated_piece(r_spec, 0.0)

        self.assertIsNone(compute_ifp(rot, 99.0, 50.0))
        self.assertIsNone(compute_ifp(rot, 100.0, 49.0))

        # Exact fit 100 x 50 -> degenerate point IFP at (0, 0)
        sheet = NfpSheet(100.0, 50.0, cache=cache)
        pos = sheet.find_best_position(rot)
        self.assertEqual(pos, (0.0, 0.0))

    def test_pop_clear_deadline_and_rules(self) -> None:
        r_spec = PieceSpec("R1", 2, vertices=[(0, 0), (50, 0), (50, 40), (0, 40)])
        sheet = NfpSheet(300.0, 200.0)
        rot = sheet.cache.get_rotated_piece(r_spec, 0.0)

        p1 = sheet.find_best_position(rot)
        self.assertEqual(p1, (0.0, 0.0))
        sheet.insert(rot, 0.0, 0.0)

        # Pop undoes insert -> (0, 0) available again
        sheet.pop()
        self.assertEqual(len(sheet), 0)
        self.assertEqual(sheet.find_best_position(rot), (0.0, 0.0))

        sheet.insert(rot, 0.0, 0.0)
        p2_bu = sheet.find_best_position(rot, rule="bottom_up")
        p2_mb = sheet.find_best_position(rot, rule="min_bound")
        self.assertIsNotNone(p2_bu)
        self.assertIsNotNone(p2_mb)
        # bottom_up prefers y=0 next to R1; min_bound stacks at x=0 (y > 40) to keep max_x=50
        assert p2_bu is not None and p2_mb is not None
        self.assertAlmostEqual(p2_bu[1], 0.0, places=6)
        self.assertAlmostEqual(p2_mb[0], 0.0, places=6)

        # Expired deadline returns None immediately
        self.assertIsNone(sheet.find_best_position(rot, deadline=time.perf_counter() - 1.0))

        with self.assertRaises(ValueError):
            sheet.find_best_position(rot, rule="invalid_rule")

        # clear() resets pieces while keeping NFP cache warm
        cached_before = len(sheet.cache)
        sheet.clear()
        self.assertEqual(len(sheet), 0)
        self.assertEqual(len(sheet.cache), cached_before)

    @unittest.skipUnless(DATASET_FILE.exists(), "dataset not cloned")
    def test_real_dataset_multi_set_nesting(self) -> None:
        """Pack multiple complete garment sets from set_000000.json and verify with checker."""
        inst = load_instance(DATASET_FILE)
        sheet = NfpSheet(inst.length, inst.width)
        ordered_specs = sorted(inst.pieces, key=piece_area, reverse=True)
        placements = []

        t0 = time.perf_counter()
        target_sets = 2
        for set_id in range(1, target_sets + 1):
            for spec in ordered_specs:
                rot = sheet.cache.get_rotated_piece(spec, 0.0)
                for _ in range(spec.quantity):
                    pos = sheet.find_best_position(rot, rule="bottom_left")
                    self.assertIsNotNone(pos, f"Failed placing {spec.piece_id} in set {set_id}")
                    assert pos is not None
                    sheet.insert(rot, pos[0], pos[1])
                    placements.append(build_placement(set_id, rot, pos[0], pos[1]))
        elapsed = time.perf_counter() - t0

        res = check_solution(inst, placements)
        self.assertTrue(res.valid, res.errors)
        self.assertEqual(res.num_sets, target_sets)
        self.assertLess(elapsed, 15.0)


if __name__ == "__main__":
    unittest.main()
