"""Run the local demo with python -m ui.server."""
import argparse
import json
import math
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from shapely.geometry import Polygon

from src.checker import CheckResult, check_solution
from src.geometry_utils import build_placement
from src.io_parser import load_instance
from src.nfp import NfpSheet
from src.solver import solve
from src.visualizer import render_svg

ROOT = Path(__file__).parent
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/sample.json": ("sample.json", "application/json")}
SOLVER_LOCK = threading.Lock()
MAX_REQUEST_BYTES = 2_097_152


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
        poly = Polygon(points)
        if not poly.is_valid or poly.area <= 0:
            raise ValueError(f"Đa giác thứ {i} bị suy biến hoặc tự cắt.")
        if not poly.exterior.is_ccw:
            raise ValueError(
                f"Đa giác thứ {i} phải liệt kê các đỉnh theo thứ tự ngược chiều kim đồng hồ (CCW)."
            )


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

    sheet_area = float(instance.length * instance.width)
    start = time.perf_counter()
    placements = solve(instance, time_limit_sec=limit)
    method = "src.solver"
    preview_deadline = start + max(0.1, limit - min(0.6, limit * 0.25))
    if not placements and time.perf_counter() < preview_deadline:
        preview = preview_nfp(instance, preview_deadline)
        if preview:
            method = "NFP (demo)"
            placements = preview
    elapsed = time.perf_counter() - start
    timed_out = elapsed > limit
    raw_result = check_solution(instance, placements)

    # Apply official penalty rule: invalid or timed-out runs receive WA = L * W (n = 0).
    if timed_out or not raw_result.valid:
        errors = list(raw_result.errors)
        if timed_out:
            errors.insert(0, f"Vượt quá thời gian cho phép ({elapsed:.2f}s > {limit}s).")
        result = CheckResult(
            valid=False,
            num_sets=0,
            waste_area=sheet_area,
            utilization=0.0,
            errors=errors,
            gap_pairs=raw_result.gap_pairs,
        )
    else:
        result = raw_result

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
        path = urlsplit(self.path).path
        asset = ASSETS.get(path)
        if not asset:
            return self.send_error(404)
        filename, mime = asset
        self.send_body(200, (ROOT / filename).read_bytes(), mime)

    def do_POST(self):
        path = urlsplit(self.path).path
        if path != "/solve":
            return self.send_body(404, {"error": "Đường dẫn không tồn tại."})
        if self.headers.get_content_type() != "application/json":
            return self.send_body(400, {"error": "Yêu cầu phải có Content-Type: application/json."})
        if not SOLVER_LOCK.acquire(blocking=False):
            return self.send_body(409, {"error": "Solver đang chạy. Hãy thử lại sau."})
        try:
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self.send_body(400, {"error": "Content-Length không hợp lệ."})
            if size <= 0:
                return self.send_body(400, {"error": "Nội dung yêu cầu trống."})
            if size > MAX_REQUEST_BYTES:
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
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as exc:
        print(
            f"Khong the mo cong {args.port} ({exc}). "
            f"Co the cong dang duoc su dung; hay dong phien demo cu hoac dung --port.",
            file=sys.stderr,
            flush=True,
        )
        sys.exit(2)
    with server:
        print(f"Mở http://127.0.0.1:{args.port}", flush=True)
        if args.open:
            webbrowser.open(f"http://127.0.0.1:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
