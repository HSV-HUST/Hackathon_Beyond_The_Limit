"""Deadline and incomplete-set rollback checks."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.checker import check_solution, load_placements
from src.geometry_utils import SheetCollisionIndex
from src.io_parser import PieceSpec, ProblemInstance, dump_placements
from src.solver import solve_blf as solve


class TestSolverTimeout(unittest.TestCase):
    def test_deadline_during_preparation(self):
        instance = ProblemInstance(100, 100, [PieceSpec("C", 1, radius=5)])
        with patch("src.solver.time.monotonic", side_effect=[0.0, 0.0, 0.0, 1.0]):
            placements = solve(instance, 1.0)
        self.assertEqual(placements, [])
        self.assertTrue(check_solution(instance, placements).valid)

    def test_timeout_after_first_piece_of_second_set(self):
        instance = ProblemInstance(6000, 1500, [
            PieceSpec("R1", 2, vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
            PieceSpec("C1", 1, radius=50),
        ])
        events = []
        original_insert = SheetCollisionIndex.insert
        original_pop = SheetCollisionIndex.pop

        def insert(index, *args):
            original_insert(index, *args)
            events.append("insert")

        def pop(index):
            original_pop(index)
            events.append("pop")

        def clock():
            return 1.0 if events.count("insert") >= 4 else 0.0

        with patch("src.solver.time.monotonic", side_effect=clock), \
             patch.object(SheetCollisionIndex, "insert", insert), \
             patch.object(SheetCollisionIndex, "pop", pop):
            placements = solve(instance, 1.0)
        self.assertEqual(events, ["insert"] * 4 + ["pop"])
        self.assertEqual(len(placements), 3)
        self.assertEqual({p.set_id for p in placements}, {1})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            dump_placements(placements, path)
            result = check_solution(instance, load_placements(path))
        self.assertTrue(result.valid, result.errors)
        self.assertEqual(result.num_sets, 1)

    def test_oversized_and_last_piece_does_not_fit(self):
        oversized = ProblemInstance(50, 50, [PieceSpec("C", 1, radius=30)])
        result = check_solution(oversized, solve(oversized, 1.0))
        self.assertTrue(result.valid, result.errors)
        self.assertEqual((result.num_sets, result.waste_area), (0, 2500))

        instance = ProblemInstance(10, 10, [
            PieceSpec("square", 2, vertices=[(0, 0), (10, 0), (10, 10), (0, 10)])
        ])
        events = []
        original_insert = SheetCollisionIndex.insert
        original_pop = SheetCollisionIndex.pop

        def insert(index, *args):
            original_insert(index, *args)
            events.append("insert")

        def pop(index):
            original_pop(index)
            events.append("pop")

        with patch("src.solver.time.monotonic", return_value=0.0), \
             patch.object(SheetCollisionIndex, "insert", insert), \
             patch.object(SheetCollisionIndex, "pop", pop):
            placements = solve(instance, 1.0)
        self.assertEqual(events, ["insert", "pop"])
        self.assertEqual(placements, [])
        self.assertTrue(check_solution(instance, placements).valid)
