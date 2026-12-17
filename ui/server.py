"""Run the local demo with python -m ui.server."""
import argparse
import json
import math
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from shapely.geometry import Polygon

from src.checker import check_solution
from src.geometry_utils import build_placement
from src.nfp import NfpSheet
from src.io_parser import load_instance
from src.solver import solve
from src.visualizer import render_svg

ROOT = Path(__file__).parent
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/sample.json": ("sample.json", "application/json")}
SOLVER_LOCK = threading.Lock()


def validate(data):
    if not isinstance(data, dict) or any(
        type(data.get(k)) is not int or not 0 < data[k] <= 10**9 for k in ("L", "W")
    ):
        raise ValueError("L và W phải là số nguyên dương (mm).")
    pieces = data.get("pieces")
    if not isinstance(pieces, list) or not 1 <= len(pieces) <= 30:
        raise ValueError("Danh sách pieces phải có từ 1 đến 30 loại mảnh.")
    ids = set()
    count = 0
    for i, piece in enumerate(pieces, 1):
        if not isinstance(piece, dict) or type(piece.get("id")) not in (str, int):
            raise ValueError(f"Mảnh thứ {i} thiếu mã id hợp lệ.")
        pid = str(piece["id"])
        if not pid.strip() or pid in ids or not pid.isprintable():
            raise ValueError(f"Mã mảnh thứ {i} bị trùng hoặc không hợp lệ.")
        ids.add(pid)
        if type(piece.get("quantity")) is not int or piece["quantity"] < 1:
            raise ValueError(f"Số lượng mảnh thứ {i} phải là số nguyên dương.")
        count += piece["quantity"]
        if count > 40:
            raise ValueError("Một bộ có tối đa 40 mảnh.")
        if "radius" in piece:
            if "vertices" in piece or type(piece["radius"]) is not int or not 1 <= piece["radius"] <= 10**9:
                raise ValueError(f"Kiểm tra bán kính và kiểu hình của mảnh thứ {i}.")
            continue
        points = piece.get("vertices")
        if not isinstance(points, list) or not 3 <= len(points) <= 256:
            raise ValueError(f"Mảnh thứ {i} cần từ 3 đến 256 đỉnh.")
        for point in points:
            if not isinstance(point, list) or len(point) != 2 or not all(
                type(n) in (int, float) and abs(n) <= 10**9 and math.isfinite(n) for n in point
            ):
                raise ValueError(f"Tọa độ mảnh thứ {i} không hợp lệ.")
        if not Polygon(points).is_valid:
            raise ValueError(f"Đa giác thứ {i} bị suy biến hoặc tự cắt.")


def preview_nfp(instance, deadline):
    """Use the existing NFP placer, keeping only complete sets."""
    sheet = NfpSheet(instance.length, instance.width)
    output = []
    set_id = 1
    while time.perf_counter() < deadline:
        pending = []
        for spec in instance.pieces:
            piece = sheet.cache.get_rotated_piece(spec)
            for _ in range(spec.quantity):
                pos = sheet.find_best_position(piece, deadline=deadline)
                if pos is None:
                    return output
                sheet.insert(piece, *pos)
                pending.append(build_placement(set_id, piece, *pos))
        output.extend(pending)
        set_id += 1
    return output


def run_layout(data, limit):
    validate(data)
    if type(limit) is not int or not 1 <= limit <= 120:
        raise ValueError("Thời gian chạy phải từ 1 đến 120 giây.")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "input.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        instance = load_instance(path)
    start = time.perf_counter()
    placements = solve(instance, time_limit_sec=limit)
    method = "src.solver"
    if not placements and time.perf_counter() < start + limit:
        method = "NFP (demo)"
        placements = preview_nfp(instance, start + limit)
    elapsed = time.perf_counter() - start
    result = check_solution(instance, placements)
    return dict(method=method, svg=render_svg(instance, placements, result=result),
                sets=result.num_sets, waste=result.waste_area, usage=result.utilization,
                elapsed=elapsed, valid=result.valid, errors=result.errors[:3],
                pieces=len(placements), length=instance.length, width=instance.width)


class Handler(BaseHTTPRequestHandler):
    def send_body(self, status, data, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        asset = ASSETS.get(self.path)
        if not asset:
            return self.send_error(404)
        filename, mime = asset
        self.send_body(200, (ROOT / filename).read_bytes(), mime)

    def do_POST(self):
        if self.path != "/solve" or self.headers.get_content_type() != "application/json":
            return self.send_error(400)
        if not SOLVER_LOCK.acquire(blocking=False):
            return self.send_body(409, {"error": "Solver đang chạy. Hãy thử lại sau."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2_097_152:
                return self.send_body(413, {"error": "Dữ liệu vượt giới hạn 2 MB."})
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                raise ValueError("Yêu cầu không hợp lệ.")
            result = run_layout(request.get("data"), request.get("limit"))
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            return self.send_body(400, {"error": "Nội dung JSON không hợp lệ."})
        except ValueError as exc:
            return self.send_body(400, {"error": str(exc)})
        except Exception:
            self.log_error("Solver failed")
            return self.send_body(500, {"error": "Lỗi xử lý hình học. Hãy kiểm tra các mảnh."})
        finally:
            SOLVER_LOCK.release()
        self.send_body(200, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="Open the demo in a browser")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Mở http://127.0.0.1:{args.port}", flush=True)
        if args.open:
            webbrowser.open(f"http://127.0.0.1:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
