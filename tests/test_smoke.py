"""Smoke tests for I/O format and baseline solver."""

import json
import tempfile
import unittest
from pathlib import Path

from src.checker import check_solution, load_placements, set_total_area
from src.io_parser import Placement, dump_placements, load_instance
from src.solver import solve


class TestSmoke(unittest.TestCase):
    def test_example_io_and_solve(self) -> None:
        sample = {
            "L": 6000,
            "W": 1500,
            "pieces": [
                {"id": "R1", "quantity": 2, "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
                {"id": "C1", "quantity": 1, "radius": 50},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "input.json"
            out_path = Path(tmp) / "output.json"
            in_path.write_text(json.dumps(sample), encoding="utf-8")

            instance = load_instance(in_path)
            self.assertEqual(instance.length, 6000)
            self.assertEqual(instance.width, 1500)
            self.assertEqual(len(instance.pieces), 2)
            self.assertGreater(set_total_area(instance), 0.0)

            placements = solve(instance, time_limit_sec=0.5)
            dump_placements(placements, out_path)
            res = check_solution(instance, load_placements(out_path))
            self.assertTrue(res.valid, res.errors)
            self.assertGreaterEqual(res.num_sets, 1)

    def test_oversized_piece_returns_empty(self) -> None:
        sample = {"L": 50, "W": 50, "pieces": [{"id": "C1", "quantity": 1, "radius": 30}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            path.write_text(json.dumps(sample), encoding="utf-8")
            instance = load_instance(path)
            placements = solve(instance, time_limit_sec=0.5)
            self.assertEqual(placements, [])
            self.assertTrue(check_solution(instance, placements).valid)

    def test_dump_placement_format(self) -> None:
        placements = [
            Placement(
                set_id=1,
                piece_id="R1",
                vertices=[(0.0, 0.0), (60.0, 0.0), (60.0, 80.0), (0.0, 80.0)],
            ),
            Placement(set_id=1, piece_id="C1", center=(260.0, 50.0)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "output.json"
            dump_placements(placements, out_path)
            data = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["placements"]), 2)
            self.assertIn("vertices", data["placements"][0])
            self.assertIn("center", data["placements"][1])


if __name__ == "__main__":
    unittest.main()
