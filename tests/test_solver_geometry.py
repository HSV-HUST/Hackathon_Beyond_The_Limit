"""Phase E solver geometry checks using the local checker."""

import tempfile
import unittest
from collections import Counter
from pathlib import Path

from src.checker import check_solution, load_placements
from src.geometry_utils import rotate_vertices
from src.io_parser import PieceSpec, Placement, ProblemInstance, dump_placements
from src.solver import solve, solve_blf


class TestSolverGeometry(unittest.TestCase):
    def test_cardinal_rotations_and_tiny_negative_angle(self):
        for angle, expected in ((0, (2, 3)), (90, (-3, 2)), (180, (-2, -3)),
                                (270, (3, -2)), (-90, (3, -2)), (450, (-3, 2))):
            with self.subTest(angle=angle):
                self.assertEqual(rotate_vertices([(2, 3)], angle), [expected])
        self.assertNotEqual(rotate_vertices([(1, 0)], -1e-15)[0][1], 0)

    def check_roundtrip(self, instance):
        placements = solve(instance, 0.5)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "solution.json"
            dump_placements(placements, path)
            result = load_placements(path)
        check = check_solution(instance, result)
        self.assertTrue(check.valid, check.errors)
        self.assertGreaterEqual(check.num_sets, 1)
        expected = Counter({piece.piece_id: piece.quantity for piece in instance.pieces})
        for set_id in {piece.set_id for piece in result}:
            self.assertEqual(Counter(p.piece_id for p in result if p.set_id == set_id), expected)
        return result

    def test_r1_c1(self):
        self.check_roundtrip(ProblemInstance(6000, 1500, [
            PieceSpec("R1", 2, vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
            PieceSpec("C1", 1, radius=50),
        ]))

    def test_rotation_required(self):
        instance = ProblemInstance(60, 80, [
            PieceSpec("R", 1, vertices=[(0, 0), (80, 0), (80, 60), (0, 60)]),
        ])
        vertices = self.check_roundtrip(instance)[0].vertices
        self.assertEqual(len(vertices), 4)
        self.assertAlmostEqual(vertices[1][0] - vertices[0][0], 0)
        self.assertAlmostEqual(abs(vertices[1][1] - vertices[0][1]), 80)

    def test_concave_and_circle(self):
        self.check_roundtrip(ProblemInstance(200, 200, [
            PieceSpec("L", 1, vertices=[(0, 0), (80, 0), (80, 20), (20, 20), (20, 80), (0, 80)]),
            PieceSpec("C", 1, radius=5),
        ]))

    def test_checker_gap_and_edge(self):
        square = [(0, 0), (10, 0), (10, 10), (0, 10)]
        instance = ProblemInstance(30, 20, [PieceSpec("S", 2, vertices=square)])
        first = Placement(1, "S", vertices=square)
        for x, valid in ((11, True), (10.99, False)):
            with self.subTest(x=x):
                second = Placement(1, "S", vertices=[(a + x, b) for a, b in square])
                self.assertEqual(check_solution(instance, [first, second]).valid, valid)

    def test_solve_blf_orderings_angle_steps_and_validation(self):
        instance = ProblemInstance(400, 250, [
            PieceSpec("L1", 1, vertices=[(0, 0), (80, 0), (80, 20), (20, 20), (20, 60), (0, 60)]),
            PieceSpec("R1", 1, vertices=[(0, 0), (40, 0), (40, 30), (0, 30)]),
            PieceSpec("C1", 1, radius=15),
        ])
        for ordering in ("area", "perimeter", "concavity"):
            for step in (15, 30):
                with self.subTest(ordering=ordering, angle_step=step):
                    placements = solve_blf(
                        instance, time_limit_sec=1.0, ordering=ordering, angle_step=step
                    )
                    res = check_solution(instance, placements)
                    self.assertTrue(res.valid, res.errors)
                    self.assertGreaterEqual(res.num_sets, 1)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "blf_solution.json"
            placements = solve_blf(instance, time_limit_sec=1.0, ordering="concavity", angle_step=15)
            dump_placements(placements, path)
            res = check_solution(instance, load_placements(path))
            self.assertTrue(res.valid, res.errors)
            self.assertGreaterEqual(res.num_sets, 1)

        with self.assertRaises(ValueError):
            solve_blf(instance, ordering="invalid")
        with self.assertRaises(ValueError):
            solve_blf(instance, angle_step=45)
        with self.assertRaises(ValueError):
            solve_blf(instance, angle_step=0)
