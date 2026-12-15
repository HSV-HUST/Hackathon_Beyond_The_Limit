"""Unit tests for official benchmark scoring rules and dataset discovery."""

import json
import tempfile
import time
import unittest
from pathlib import Path

from benchmark.run_benchmark import evaluate_instance, resolve_json_files
from src.io_parser import PieceSpec, Placement, ProblemInstance


class TestBenchmarkRules(unittest.TestCase):
    def setUp(self) -> None:
        self.instance = ProblemInstance(
            length=6000,
            width=1500,
            pieces=[
                PieceSpec(
                    piece_id="R1",
                    quantity=2,
                    vertices=[(0.0, 0.0), (60.0, 0.0), (60.0, 80.0), (0.0, 80.0)],
                )
            ],
        )
        self.sheet_area = 6000.0 * 1500.0

    def test_resolve_json_files_auto_detects_train_subdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            train = root / "train"
            train.mkdir()
            (train / "set_000001.json").write_text(json.dumps({}), encoding="utf-8")
            (train / "set_000000.json").write_text(json.dumps({}), encoding="utf-8")

            found = resolve_json_files(root)
            self.assertEqual([p.name for p in found], ["set_000000.json", "set_000001.json"])

            found_limited = resolve_json_files(root, limit=1)
            self.assertEqual([p.name for p in found_limited], ["set_000000.json"])

            found_all_zero = resolve_json_files(root, limit=0)
            self.assertEqual([p.name for p in found_all_zero], ["set_000000.json", "set_000001.json"])

    def test_manifest_order_and_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            train = root / "train"
            train.mkdir()
            for name in ("a.json", "b.json", "c.json"):
                (train / name).write_text("{}", encoding="utf-8")
            manifest = root / "dev.txt"
            manifest.write_text("c.json\na.json\n", encoding="utf-8")

            files = resolve_json_files(root, manifest=manifest)
            self.assertEqual([path.name for path in files], ["c.json", "a.json"])
            self.assertEqual(resolve_json_files(root, 1, manifest=manifest), files[:1])

            manifest.write_text("c.json\nmissing.json\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing.json"):
                resolve_json_files(root, 1, manifest=manifest)

            manifest.write_text("c.json\nc.json\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unique"):
                resolve_json_files(root, manifest=manifest)

    def test_valid_solution_scored_normally(self) -> None:
        def valid_solver(_inst: ProblemInstance, _tl: float) -> list[Placement]:
            return [
                Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
                Placement(set_id=1, piece_id="R1", vertices=[(61, 0), (121, 0), (121, 80), (61, 80)]),
            ]

        entry = evaluate_instance(self.instance, solver_fn=valid_solver, time_limit_sec=10.0)
        self.assertEqual(entry.status, "OK")
        self.assertTrue(entry.valid)
        self.assertFalse(entry.timed_out)
        self.assertEqual(entry.num_sets, 1)
        self.assertAlmostEqual(entry.waste_area, self.sheet_area - 2 * 60 * 80, places=6)

    def test_invalid_solution_penalized_to_full_sheet_wa(self) -> None:
        # Violates 1 mm gap (0.5 mm apart)
        def bad_solver(_inst: ProblemInstance, _tl: float) -> list[Placement]:
            return [
                Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
                Placement(set_id=1, piece_id="R1", vertices=[(60.5, 0), (120.5, 0), (120.5, 80), (60.5, 80)]),
            ]

        entry = evaluate_instance(self.instance, solver_fn=bad_solver, time_limit_sec=10.0)
        self.assertEqual(entry.status, "INVALID")
        self.assertFalse(entry.valid)
        self.assertEqual(entry.num_sets, 0)
        self.assertEqual(entry.waste_area, self.sheet_area)
        self.assertEqual(entry.utilization, 0.0)
        self.assertGreater(entry.errors_count, 0)

    def test_timeout_penalized_to_full_sheet_wa(self) -> None:
        def slow_solver(_inst: ProblemInstance, _tl: float) -> list[Placement]:
            time.sleep(0.05)
            return [
                Placement(set_id=1, piece_id="R1", vertices=[(0, 0), (60, 0), (60, 80), (0, 80)]),
                Placement(set_id=1, piece_id="R1", vertices=[(61, 0), (121, 0), (121, 80), (61, 80)]),
            ]

        entry = evaluate_instance(self.instance, solver_fn=slow_solver, time_limit_sec=0.01)
        self.assertEqual(entry.status, "TIMEOUT")
        self.assertFalse(entry.valid)
        self.assertTrue(entry.timed_out)
        self.assertEqual(entry.num_sets, 0)
        self.assertEqual(entry.waste_area, self.sheet_area)
        self.assertEqual(entry.utilization, 0.0)


if __name__ == "__main__":
    unittest.main()
