"""Regression checks for per-solve failed-position caching."""

import unittest
from collections import Counter
from unittest.mock import patch

from src.checker import check_solution
from src.geometry_utils import SheetCollisionIndex
from src.io_parser import PieceSpec, ProblemInstance
from src.solver import solve_blf as solve


class TestSolverCache(unittest.TestCase):
    def test_failed_positions_are_reused_but_do_not_leak_between_solves(self):
        instance = ProblemInstance(25, 10, [PieceSpec("circle", 1, radius=4)])
        original = SheetCollisionIndex.can_place
        runs = []
        for _ in range(2):
            calls = Counter()

            def can_place(index, rotation, x, y):
                calls[(x, y)] += 1
                return original(index, rotation, x, y)

            with patch.object(SheetCollisionIndex, "can_place", can_place):
                placements = solve(instance, 1.0)
            self.assertTrue(check_solution(instance, placements).valid)
            self.assertGreaterEqual(len(placements), 2)
            runs.append(calls)
        self.assertEqual(runs[0], runs[1])
        # The origin succeeds once, then fails once; later sets skip it.
        self.assertEqual(runs[0][(0.0, 0.0)], 2)

    def test_later_angle_and_new_position_are_tried(self):
        instance = ProblemInstance(15, 8, [PieceSpec(
            "rectangle", 1, vertices=[(0, 0), (7, 0), (7, 3), (0, 3)]
        )])
        original = SheetCollisionIndex.can_place
        calls = []

        def can_place(index, rotation, x, y):
            calls.append((rotation.angle_deg, x, y))
            return original(index, rotation, x, y)

        with patch.object(SheetCollisionIndex, "can_place", can_place):
            placements = solve(instance, 1.0)
        self.assertTrue(check_solution(instance, placements).valid)
        self.assertTrue(any(angle != 0 for angle, _, _ in calls))
        self.assertTrue(any(x != 0 or y != 0 for _, x, y in calls))

    def test_timeout_inside_angle_search(self):
        instance = ProblemInstance(10, 10, [PieceSpec(
            "rectangle", 1, vertices=[(0, 0), (20, 0), (20, 5), (0, 5)]
        )])
        calls = []

        def can_place(index, rotation, x, y):
            calls.append(rotation.angle_deg)
            return False

        def clock():
            return 1.0 if len(calls) >= 2 else 0.0

        with patch("src.solver.time.monotonic", side_effect=clock), \
             patch.object(SheetCollisionIndex, "can_place", can_place):
            placements = solve(instance, 1.0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(placements, [])

    def test_later_rotation_can_fit(self):
        instance = ProblemInstance(60, 80, [PieceSpec(
            "rectangle", 1, vertices=[(0, 0), (80, 0), (80, 60), (0, 60)]
        )])
        calls = []
        original = SheetCollisionIndex.can_place

        def can_place(index, rotation, x, y):
            result = original(index, rotation, x, y)
            calls.append((rotation.angle_deg, x, y, result))
            return result

        with patch.object(SheetCollisionIndex, "can_place", can_place):
            placements = solve(instance, 1.0)
        self.assertTrue(check_solution(instance, placements).valid)
        self.assertEqual(len(placements), 1)
        self.assertTrue(any(angle == 0 and not valid for angle, _, _, valid in calls))
        self.assertTrue(any(angle != 0 and valid for angle, _, _, valid in calls))

    def test_failed_position_is_scoped_to_piece_spec(self):
        instance = ProblemInstance(30, 10, [
            PieceSpec("large", 1, radius=4), PieceSpec("small", 1, radius=2)
        ])
        calls = []
        original = SheetCollisionIndex.can_place

        def can_place(index, rotation, x, y):
            result = original(index, rotation, x, y)
            calls.append((rotation.spec.piece_id, x, y, result))
            return result

        with patch.object(SheetCollisionIndex, "can_place", can_place):
            placements = solve(instance, 1.0)
        self.assertTrue(check_solution(instance, placements).valid)
        self.assertTrue(any(name == "large" and x == y == 0 and not ok
                            for name, x, y, ok in calls))
        self.assertTrue(any(name == "small" and x == y == 0 and not ok
                            for name, x, y, ok in calls))

    def test_cache_limit_still_finds_valid_placements(self):
        instance = ProblemInstance(40, 10, [PieceSpec("circle", 1, radius=4)])
        calls = Counter()
        original = SheetCollisionIndex.can_place

        def can_place(index, rotation, x, y):
            calls[(x, y)] += 1
            return original(index, rotation, x, y)

        with patch("src.solver._MAX_CACHE_POSITIONS", 1), \
             patch.object(SheetCollisionIndex, "can_place", can_place):
            placements = solve(instance, 1.0)
        self.assertTrue(check_solution(instance, placements).valid)
        self.assertGreaterEqual(len(placements), 3)
        self.assertTrue(any(count > 1 for point, count in calls.items() if point != (0.0, 0.0)))
