import unittest
from xml.etree import ElementTree as ET

from src.io_parser import PieceSpec, Placement, ProblemInstance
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
        self.assertIn("0 bộ", "".join(svg.itertext()))
