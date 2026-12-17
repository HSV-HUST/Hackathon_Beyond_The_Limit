"""Web demo integration with the real checker and SVG renderer."""
import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch
from xml.etree import ElementTree

from src.io_parser import Placement
from ui import server

DATA = {"L": 100, "W": 80, "pieces": [{"id": "C", "quantity": 1, "radius": 10}]}


class WebDemoTests(unittest.TestCase):
    def test_solver_result(self):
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

    @patch.object(server, "solve", return_value=[])
    def test_preview_only_keeps_complete_sets(self, _solve):
        data = dict(DATA, L=25, W=25)
        result = server.run_layout(data, 2)
        self.assertEqual(result["method"], "NFP (demo)")
        self.assertTrue(result["valid"])
        self.assertEqual(result["sets"], 1)
        data["pieces"] = [dict(DATA["pieces"][0], quantity=2)]
        self.assertEqual(server.run_layout(data, 2)["pieces"], 0)

    def test_invalid_input(self):
        for data, limit in [(DATA, 0), (DATA, 121), (DATA, True),
                            (dict(DATA, pieces=DATA["pieces"] * 2), 1), ({}, 1)]:
            with self.subTest(data=data, limit=limit), self.assertRaises(ValueError):
                server.run_layout(data, limit)

    def test_http(self):
        with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as http:
            thread = Thread(target=http.serve_forever, args=(0.02,))
            thread.start()
            try:
                client = HTTPConnection(*http.server_address, timeout=6)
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
