import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from src.io_parser import PieceSpec, Placement, ProblemInstance
from src.visualizer import main as visualizer_main
from src.visualizer import render_svg


class TestVisualizer(unittest.TestCase):
    def test_correct_axis_colors_and_escaped_labels(self):
        vertices = [(0, 0), (10, 0), (0, 20)]
        instance = ProblemInstance(100, 50, [
            PieceSpec("A&B", 1, vertices), PieceSpec("C", 1, radius=5)
        ])
        placements = [Placement(1, "A&B", vertices), Placement(1, "C", center=(30, 10))]
        svg = ET.fromstring(render_svg(instance, placements))
        triangle = svg.find(".//{*}polygon")
        circle = svg.find(".//{*}circle")
        self.assertEqual(triangle.get("points"), "0,50 10,50 0,30")
        self.assertIn("A&B", triangle.find("{*}title").text)
        self.assertEqual(circle.get("cy"), "40")
        self.assertEqual(circle.get("r"), "5")
        self.assertEqual(triangle.get("fill"), circle.get("fill"))

    def test_only_offending_copies_marked_across_sets(self):
        instance = ProblemInstance(100, 50, [PieceSpec("C", 2, radius=5)])
        placements = [Placement(sid, "C", center=(x, 10))
                      for sid, x in [(2, 26.5), (1, 5), (2, 60), (1, 16)]]
        svg = ET.fromstring(render_svg(instance, placements))
        circles = svg.findall(".//{*}circle")
        # 5 to 16 is exactly 1 mm clearance, 16 to 26.5 is only 0.5 mm.
        self.assertEqual([c.get("data-gap") for c in circles], ["true", "false", "false", "true"])
        self.assertNotEqual(circles[1].get("fill"), circles[2].get("fill"))
        self.assertEqual(circles[0].get("fill"), circles[3].get("fill"))

    def test_empty_sheet(self):
        svg = ET.fromstring(render_svg(ProblemInstance(6000, 1500, []), []))
        text = "".join(svg.itertext())
        self.assertIn("0 bộ", text)
        self.assertIn("WA 9,000,000 mm²", text)

    def test_invalid_dimensions_unknown_piece_and_nan(self):
        with self.assertRaises(ValueError):
            render_svg(ProblemInstance(0, 50, []), [])
        with self.assertRaises(ValueError):
            render_svg(ProblemInstance(100, -10, []), [])

        inst = ProblemInstance(100, 50, [
            PieceSpec("R1", 1, [(0, 0), (10, 0), (10, 10), (0, 10)]),
            PieceSpec("C1", 1, radius=5),
        ])
        with self.assertRaises(ValueError):
            render_svg(inst, [Placement(1, "UNKNOWN", [(0, 0), (10, 0), (10, 10), (0, 10)])])
        with self.assertRaises(ValueError):
            render_svg(inst, [Placement(1, "R1", [(float("nan"), 0), (10, 0), (10, 10), (0, 10)])])
        with self.assertRaises(ValueError):
            render_svg(inst, [Placement(1, "C1", center=(float("inf"), 10))])

    def test_cli_outputs_svg_and_rejects_non_svg(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_path = root / "in.json"
            out_path = root / "out.json"
            svg_path = root / "layout.svg"
            png_path = root / "layout.png"

            in_path.write_text(json.dumps({
                "L": 200,
                "W": 100,
                "pieces": [{"id": "C1", "quantity": 1, "radius": 10}],
            }), encoding="utf-8")
            out_path.write_text(json.dumps({
                "placements": [{"set_id": 1, "piece_id": "C1", "center": [20, 20]}],
            }), encoding="utf-8")

            with patch.object(sys, "argv", ["visualizer", str(in_path), str(out_path), str(svg_path)]):
                visualizer_main()

            self.assertTrue(svg_path.exists())
            parsed = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            self.assertTrue(parsed.tag.endswith("svg"))
            self.assertIn("WA ", "".join(parsed.itertext()))

            with patch.object(sys, "argv", ["visualizer", str(in_path), str(out_path), str(png_path)]):
                with redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        visualizer_main()
                    self.assertNotEqual(ctx.exception.code, 0)
