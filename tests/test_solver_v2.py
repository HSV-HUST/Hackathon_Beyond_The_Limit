"""Unit and regression tests for `src.ai_scorer` and MVP v2 `src.solver_v2`."""

from __future__ import annotations

import math
import time
import unittest
from pathlib import Path

from src.ai_scorer import (
    extract_orientation_features,
    find_principal_angle,
    rank_pieces_for_placement,
    select_candidate_angles,
)
from src.checker import check_solution
from src.geometry_utils import rotate_vertices
from src.io_parser import PieceSpec, ProblemInstance, load_instance
from src.solver import solve, solve_blf, solve_v2

U_VERTS = [(0, 0), (120, 0), (120, 100), (90, 100), (90, 25), (30, 25), (30, 100), (0, 100)]
DATASET_000 = Path("data/ITHackathon/train/set_000000.json")


class TestAiScorer(unittest.TestCase):
    def test_principal_angle_aligns_tilted_bar_and_preserves_axis_aligned(self) -> None:
        bar = [(0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (0.0, 20.0)]
        self.assertEqual(find_principal_angle(bar), 0.0)

        tilted = rotate_vertices(bar, 35.0)
        ang = find_principal_angle(tilted, step_deg=5.0)
        # Rotating by `ang` should lay the 35-deg tilted bar back near horizontal (~145 deg)
        aligned = rotate_vertices(tilted, ang)
        ys = [y for _, y in aligned]
        self.assertLess(max(ys) - min(ys), 22.0)

    def test_select_candidate_angles_pairs_180_and_respects_sheet_bounds(self) -> None:
        circle = PieceSpec("C", 1, radius=20)
        self.assertEqual(select_candidate_angles(circle, 500, 500, max_angles=2), [0.0])

        # Tall bar (30 x 120) on a 200 x 80 sheet only fits when rotated to 90 / 270 deg
        tall = PieceSpec("T", 1, vertices=[(0, 0), (30, 0), (30, 120), (0, 120)])
        angles = select_candidate_angles(tall, 200, 80, max_angles=2)
        self.assertEqual(set(angles), {90.0, 270.0})

    def test_rank_pieces_is_deterministic_and_prioritizes_large_concave(self) -> None:
        inst = ProblemInstance(
            600,
            300,
            [
                PieceSpec("small", 1, vertices=[(0, 0), (20, 0), (20, 20), (0, 20)]),
                PieceSpec("u_large", 1, vertices=U_VERTS),
                PieceSpec("c_mid", 1, radius=15),
            ],
        )
        r1 = [p.piece_id for p in rank_pieces_for_placement(inst)]
        r2 = [p.piece_id for p in rank_pieces_for_placement(inst)]
        self.assertEqual(r1, r2)
        self.assertEqual(r1[0], "u_large")
        feats = extract_orientation_features(inst.pieces[1], 0.0, 600, 300)
        self.assertGreater(feats.concavity, 0.25)


class TestSolverV2(unittest.TestCase):
    def setUp(self) -> None:
        self.concave_inst = ProblemInstance(
            420,
            240,
            [
                PieceSpec("U1", 1, vertices=U_VERTS),
                PieceSpec("R1", 1, vertices=[(0, 0), (40, 0), (40, 30), (0, 30)]),
                PieceSpec("C1", 1, radius=15),
            ],
        )

    def test_deterministic_with_fixed_seed_and_valid_interleaving(self) -> None:
        p1 = solve_v2(self.concave_inst, time_limit_sec=2.0, seed=42, enable_interleaving=True)
        p2 = solve_v2(self.concave_inst, time_limit_sec=2.0, seed=42, enable_interleaving=True)
        self.assertEqual(p1, p2)

        res = check_solution(self.concave_inst, p1)
        self.assertTrue(res.valid, res.errors)
        self.assertGreaterEqual(res.num_sets, 4)

    def test_beats_or_matches_blf_on_concave_cavity_instance(self) -> None:
        blf_pls = solve_blf(self.concave_inst, time_limit_sec=2.0)
        v2_pls = solve_v2(self.concave_inst, time_limit_sec=2.0, seed=42)
        r_blf = check_solution(self.concave_inst, blf_pls)
        r_v2 = check_solution(self.concave_inst, v2_pls)
        self.assertTrue(r_blf.valid and r_v2.valid)
        self.assertGreaterEqual(r_v2.num_sets, r_blf.num_sets)

    def test_edge_cases_zero_nan_empty_oversized_and_deadline(self) -> None:
        self.assertEqual(solve_v2(self.concave_inst, time_limit_sec=0.0), [])
        self.assertEqual(solve_v2(self.concave_inst, time_limit_sec=-5.0), [])
        self.assertEqual(solve_v2(self.concave_inst, time_limit_sec=float("nan")), [])

        empty_inst = ProblemInstance(6000, 1500, [])
        self.assertEqual(solve(empty_inst, time_limit_sec=1.0), [])

        oversized = ProblemInstance(50, 50, [PieceSpec("C", 1, radius=30)])
        pls = solve_v2(oversized, time_limit_sec=1.0)
        self.assertEqual(pls, [])
        self.assertTrue(check_solution(oversized, pls).valid)

        t0 = time.perf_counter()
        pls = solve_v2(self.concave_inst, time_limit_sec=1.5, seed=42)
        elapsed = time.perf_counter() - t0
        self.assertLessEqual(elapsed, 1.5)
        self.assertTrue(check_solution(self.concave_inst, pls).valid)

    @unittest.skipUnless(DATASET_000.exists(), "dataset not cloned")
    def test_real_dataset_v2_outperforms_v1_within_5s(self) -> None:
        inst = load_instance(DATASET_000)
        r_v1 = check_solution(inst, solve_blf(inst, time_limit_sec=5.0))
        t0 = time.perf_counter()
        v2_pls = solve_v2(inst, time_limit_sec=5.0, seed=42)
        dt = time.perf_counter() - t0
        r_v2 = check_solution(inst, v2_pls)

        self.assertLessEqual(dt, 5.0)
        self.assertTrue(r_v2.valid, r_v2.errors)
        self.assertGreater(r_v2.num_sets, r_v1.num_sets)


if __name__ == "__main__":
    unittest.main()
