import tempfile
import unittest
from pathlib import Path

from src.checker import check_solution, load_placements
from src.io_parser import PieceSpec, Placement, ProblemInstance, dump_placements


class TestSolverJSON(unittest.TestCase):
    def test_roundtrip_and_invalid_json(self):
        rectangle = PieceSpec(piece_id='R', quantity=1, vertices=[(0, 0), (10, 0), (10, 20), (0, 20)])
        circle = PieceSpec(piece_id='C', quantity=1, radius=2)
        instance = ProblemInstance(length=100, width=100, pieces=[rectangle, circle])
        valid = [Placement(set_id=1, piece_id='R', vertices=[(20, 0), (20, 10), (0, 10), (0, 0)]),
                 Placement(set_id=1, piece_id='C', center=(30.1234567894, 5))]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'solution.json'
            dump_placements(valid, path)
            restored = load_placements(path)
            before, after = check_solution(instance, valid), check_solution(instance, restored)
            self.assertTrue(before.valid and after.valid)
            self.assertEqual((before.num_sets, after.num_sets), (1, 1))
            self.assertEqual(restored[0], valid[0])
            self.assertEqual(restored[1].center, (30.123456789, 5.0))
            self.assertEqual((restored[1].set_id, restored[1].piece_id), (1, 'C'))
            for name, broken in {
                'missing vertex': [Placement(set_id=1, piece_id='R', vertices=valid[0].vertices[:-1]), valid[1]],
                'missing piece': valid[:1],
                'reflection': [Placement(set_id=1, piece_id='R', vertices=[(10, 0), (0, 0), (0, 20), (10, 20)]), valid[1]],
            }.items():
                with self.subTest(name=name):
                    dump_placements(broken, path)
                    result = check_solution(instance, load_placements(path))
                    print(name, result.errors)
                    self.assertFalse(result.valid)
                    self.assertTrue(result.errors)
