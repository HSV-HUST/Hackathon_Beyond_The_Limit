"""Unit tests for NFP math core (`convex_decompose`, `minkowski_sum_convex`) and `NfpCache`."""

import time
import unittest
from pathlib import Path

from shapely.geometry import MultiPoint, Polygon

from src.checker import check_solution
from src.geometry_utils import SheetCollisionIndex, build_placement
from src.io_parser import PieceSpec, ProblemInstance, load_instance
from src.nfp import NfpCache, _is_ccw_convex, convex_decompose, minkowski_sum_convex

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


if __name__ == "__main__":
    unittest.main()
