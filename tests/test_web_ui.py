"""Web demo integration with the real checker and SVG renderer."""
import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from xml.etree import ElementTree

from src.io_parser import Placement
from ui import server

DATA = {"L": 100, "W": 80, "pieces": [{"id": "C", "quantity": 1, "radius": 10}]}
DATASET_587 = Path("data/ITHackathon/train/set_000587.json")


class WebDemoTests(unittest.TestCase):
    def test_solver_result_and_svg_roles(self):
        circle = Placement(1, "C", center=(20, 30))
        with patch.object(server, "solve", return_value=[circle]) as solve:
            result = server.run_layout(DATA, 2)
        self.assertEqual(solve.call_args.kwargs["time_limit_sec"], 2)
        self.assertEqual(result["method"], "src.solver")
        self.assertTrue(result["valid"])
        self.assertEqual(result["sets"], 1)
        self.assertAlmostEqual(result["waste"], 8000 * (1 - result["usage"]))
        self.assertGreaterEqual(result["elapsed"], 0)
        svg = ElementTree.fromstring(result["svg"])
        self.assertEqual(float(svg.find(".//{*}circle").get("cy")), 50)
        self.assertIn("WA ", result["svg"])
        sheet = svg.find(".//{*}g[@data-role='sheet']")
        self.assertIsNotNone(sheet)
        self.assertTrue(sheet.get("data-sheet-viewbox"))
        self.assertTrue(svg.findall(".//{*}text[@data-role='axis']"))

    @patch.object(server, "solve", return_value=[])
    def test_preview_only_keeps_complete_sets_and_keeps_method_when_unfit(self, _solve):
        data = dict(DATA, L=25, W=25)
        result = server.run_layout(data, 2)
        self.assertEqual(result["method"], "NFP (demo)")
        self.assertTrue(result["valid"])
        self.assertEqual(result["sets"], 1)

        # When neither solve nor preview_nfp can place any complete set, method stays src.solver
        data["pieces"] = [dict(DATA["pieces"][0], quantity=2)]
        unfit = server.run_layout(data, 2)
        self.assertEqual(unfit["pieces"], 0)
        self.assertEqual(unfit["method"], "src.solver")

    def test_invalid_layout_penalized_to_full_wa(self):
        # Set 1 is valid, Set 2 overflows sheet -> overall invalid => sets=0, waste=L*W, usage=0
        placements = [
            Placement(1, "C", center=(20, 30)),
            Placement(2, "C", center=(95, 30)),
        ]
        with patch.object(server, "solve", return_value=placements):
            result = server.run_layout(DATA, 2)
        self.assertFalse(result["valid"])
        self.assertEqual(result["sets"], 0)
        self.assertEqual(result["waste"], 8000.0)
        self.assertEqual(result["usage"], 0.0)
        self.assertTrue(result["errors"])

    def test_timeout_penalized_to_full_wa(self):
        circle = Placement(1, "C", center=(20, 30))
        # Simulate elapsed = 2.5s > limit = 2s
        with patch.object(server, "solve", return_value=[circle]), patch.object(
            server.time, "perf_counter", side_effect=[100.0, 102.5]
        ):
            result = server.run_layout(DATA, 2)
        self.assertFalse(result["valid"])
        self.assertEqual(result["sets"], 0)
        self.assertEqual(result["waste"], 8000.0)
        self.assertEqual(result["usage"], 0.0)
        self.assertIn("Vượt quá thời gian", result["errors"][0])

    @patch.object(server, "solve", return_value=[])
    def test_preview_deadline_leaves_safety_margin_before_limit(self, _solve):
        captured = {}

        def fake_preview(_instance, deadline):
            captured["deadline"] = deadline
            return [Placement(1, "C", center=(20, 30))]

        with patch.object(server, "preview_nfp", side_effect=fake_preview), patch.object(
            server.time, "perf_counter", side_effect=[100.0, 100.0, 104.5]
        ):
            result = server.run_layout(DATA, 5)

        self.assertLessEqual(captured["deadline"], 104.5)
        self.assertTrue(result["valid"])
        self.assertEqual(result["sets"], 1)

    @unittest.skipUnless(DATASET_587.exists(), "dataset not cloned")
    def test_real_set_000587_default_5s_limit_succeeds(self):
        data_587 = json.loads(DATASET_587.read_text(encoding="utf-8"))
        result = server.run_layout(data_587, 5)
        self.assertTrue(result["valid"], result["errors"])
        self.assertGreater(result["sets"], 0)
        self.assertLessEqual(result["elapsed"], 5.0)

    def test_invalid_input_and_ccw_enforcement(self):
        cw_square = {"L": 100, "W": 80, "pieces": [
            {"id": "S", "quantity": 1, "vertices": [[0, 0], [0, 10], [10, 10], [10, 0]]}
        ]}
        ccw_square = {"L": 100, "W": 80, "pieces": [
            {"id": "S", "quantity": 1, "vertices": [[0, 0], [10, 0], [10, 10], [0, 10]]}
        ]}
        server.validate(ccw_square)

        for data, limit in [
            (DATA, 0),
            (DATA, 121),
            (DATA, True),
            (dict(DATA, pieces=DATA["pieces"] * 2), 1),
            ({}, 1),
            (cw_square, 1),
        ]:
            with self.subTest(data=data, limit=limit), self.assertRaises(ValueError):
                server.run_layout(data, limit)

    def test_http_routes_query_string_and_json_errors(self):
        with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as http:
            thread = Thread(target=http.serve_forever, args=(0.02,))
            thread.start()
            try:
                client = HTTPConnection(*http.server_address, timeout=6)

                # Query string on GET / should still serve index.html
                client.request("GET", "/?demo=1")
                home_resp = client.getresponse()
                home_resp.read()
                self.assertEqual(home_resp.status, 200)

                # Empty body on POST /solve -> 400 JSON (not 413)
                client.request("POST", "/solve", b"", {"Content-Type": "application/json"})
                empty_resp = client.getresponse()
                empty_payload = json.load(empty_resp)
                self.assertEqual(empty_resp.status, 400)
                self.assertIn("error", empty_payload)

                # Wrong Content-Type -> 400 JSON (not HTML)
                client.request("POST", "/solve", b"{}", {"Content-Type": "text/plain"})
                ct_resp = client.getresponse()
                ct_payload = json.load(ct_resp)
                self.assertEqual(ct_resp.status, 400)
                self.assertIn("error", ct_payload)

                # Oversized Content-Length -> 413 JSON
                client.request(
                    "POST",
                    "/solve",
                    b"",
                    {"Content-Type": "application/json", "Content-Length": str(server.MAX_REQUEST_BYTES + 1)},
                )
                big_resp = client.getresponse()
                big_payload = json.load(big_resp)
                self.assertEqual(big_resp.status, 413)
                self.assertIn("error", big_payload)

                client.request("GET", "/sample.json")
                sample = json.load(client.getresponse())
                for body, status in [(b"{", 400), (json.dumps({"data": sample, "limit": 2}), 200)]:
                    client.request("POST", "/solve", body, {"Content-Type": "application/json"})
                    response = client.getresponse()
                    payload = json.load(response)
                    self.assertEqual(response.status, status, payload)
                self.assertTrue(payload["valid"])
                self.assertGreater(payload["sets"], 0)
            finally:
                http.shutdown()
                thread.join()
