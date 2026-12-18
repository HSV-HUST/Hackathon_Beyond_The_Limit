"""Local geometry checker and evaluation metrics (mirrors official rules)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon as ShapelyPolygon

from .io_parser import PieceSpec, Placement, Point, ProblemInstance, load_instance

EPSILON = 1e-6
MIN_GAP_MM = 1.0


@dataclass
class CheckResult:
    """Validation and scoring result for a solution."""

    valid: bool
    num_sets: int
    waste_area: float
    utilization: float
    errors: List[str] = field(default_factory=list)
    # Zero-based indices into the original placements, including repeated piece IDs.
    gap_pairs: List[Tuple[int, int]] = field(default_factory=list)


@dataclass
class _FittedShape:
    """Internal representation of a validated/fitted piece for bounds & gap checks."""

    placement_index: int
    set_id: int
    piece_id: str
    is_circle: bool
    bbox: Tuple[float, float, float, float]
    fitted_vertices: Optional[List[Point]] = None
    polygon: Optional[ShapelyPolygon] = None
    center: Optional[Point] = None
    radius: Optional[float] = None


def polygon_area(vertices: List[Point]) -> float:
    """Compute unsigned area of a simple polygon using the shoelace formula."""
    n = len(vertices)
    if n < 3:
        return 0.0
    area2 = 0.0
    for i in range(n):
        x1, y1 = vertices[i]
        x2, y2 = vertices[(i + 1) % n]
        area2 += x1 * y2 - x2 * y1
    return abs(area2) * 0.5


def piece_area(piece: PieceSpec) -> float:
    """Return area of a piece in mm^2."""
    if piece.is_circle and piece.radius is not None:
        return math.pi * (piece.radius ** 2)
    if piece.vertices is not None:
        return polygon_area(piece.vertices)
    return 0.0


def set_total_area(instance: ProblemInstance) -> float:
    """Return total area A_set of one complete set of pieces in mm^2."""
    return sum(piece.quantity * piece_area(piece) for piece in instance.pieces)


def fit_rigid_transform(
    source: List[Point],
    target: List[Point],
) -> Tuple[List[Point], float]:
    """Find best-fit rotation + translation (no reflection/scaling) from source to target.

    Uses centroid alignment and complex inner product as specified in the problem statement.
    Returns (fitted_vertices, max_vertex_error).
    """
    m = len(source)
    if m == 0 or m != len(target):
        return [], float("inf")

    px_mean = sum(p[0] for p in source) / m
    py_mean = sum(p[1] for p in source) / m
    qx_mean = sum(q[0] for q in target) / m
    qy_mean = sum(q[1] for q in target) / m

    cos_num = 0.0
    sin_num = 0.0
    for (px, py), (qx, qy) in zip(source, target):
        dx = px - px_mean
        dy = py - py_mean
        ex = qx - qx_mean
        ey = qy - qy_mean
        cos_num += dx * ex + dy * ey
        sin_num += dx * ey - dy * ex

    theta = math.atan2(sin_num, cos_num)
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)

    fitted: List[Point] = []
    max_err = 0.0
    for (px, py), (qx, qy) in zip(source, target):
        dx = px - px_mean
        dy = py - py_mean
        fx = qx_mean + cos_t * dx - sin_t * dy
        fy = qy_mean + sin_t * dx + cos_t * dy
        fitted.append((fx, fy))
        err = math.hypot(qx - fx, qy - fy)
        if err > max_err:
            max_err = err

    return fitted, max_err


def _pairwise_distance(a: _FittedShape, b: _FittedShape) -> float:
    """Compute exact Euclidean distance between two fitted shapes."""
    if a.is_circle and b.is_circle:
        assert a.center is not None and b.center is not None
        assert a.radius is not None and b.radius is not None
        return math.hypot(a.center[0] - b.center[0], a.center[1] - b.center[1]) - (
            a.radius + b.radius
        )

    if not a.is_circle and not b.is_circle:
        assert a.polygon is not None and b.polygon is not None
        return float(a.polygon.distance(b.polygon))

    poly_shape = a if not a.is_circle else b
    circle_shape = b if not a.is_circle else a
    assert poly_shape.polygon is not None
    assert circle_shape.center is not None and circle_shape.radius is not None
    return (
        float(poly_shape.polygon.distance(ShapelyPoint(circle_shape.center)))
        - circle_shape.radius
    )


def check_solution(
    instance: ProblemInstance,
    placements: List[Placement],
) -> CheckResult:
    """Validate all geometric and structural constraints of a nesting solution."""
    sheet_area = float(instance.length * instance.width)
    if not placements:
        return CheckResult(
            valid=True,
            num_sets=0,
            waste_area=sheet_area,
            utilization=0.0,
        )

    errors: List[str] = []
    spec_map: Dict[str, PieceSpec] = {p.piece_id: p for p in instance.pieces}
    expected_counts: Dict[str, int] = {p.piece_id: p.quantity for p in instance.pieces}

    by_set: Dict[int, List[Tuple[int, Placement]]] = defaultdict(list)
    for idx, pl in enumerate(placements):
        if pl.piece_id not in spec_map:
            errors.append(
                f"Placement #{idx}: unknown piece_id '{pl.piece_id}' in set {pl.set_id}."
            )
        by_set[pl.set_id].append((idx, pl))

    invalid_sets: Set[int] = set()
    fitted_shapes: List[_FittedShape] = []

    for set_id, set_placements in sorted(by_set.items()):
        counts: Dict[str, int] = defaultdict(int)
        for _, pl in set_placements:
            counts[pl.piece_id] += 1

        # Verify every piece type has exact required quantity
        for pid, req_qty in expected_counts.items():
            got_qty = counts.get(pid, 0)
            if got_qty != req_qty:
                invalid_sets.add(set_id)
                errors.append(
                    f"Set {set_id}: piece '{pid}' expected quantity {req_qty}, got {got_qty}."
                )

        for pid in counts:
            if pid not in expected_counts:
                invalid_sets.add(set_id)

        for idx, pl in set_placements:
            spec = spec_map.get(pl.piece_id)
            if spec is None:
                invalid_sets.add(set_id)
                continue

            if spec.is_circle:
                if pl.center is None or pl.vertices is not None:
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': circle must provide 'center' only."
                    )
                    continue
                assert spec.radius is not None
                cx, cy = pl.center
                if not (math.isfinite(cx) and math.isfinite(cy)):
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': circle center ({cx}, {cy}) contains NaN or Inf."
                    )
                    continue
                r = float(spec.radius)
                if (
                    cx < r - EPSILON
                    or cx > instance.length - r + EPSILON
                    or cy < r - EPSILON
                    or cy > instance.width - r + EPSILON
                ):
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': circle center ({cx}, {cy}) "
                        f"with radius {r} exceeds sheet [0, {instance.length}] x [0, {instance.width}]."
                    )
                fitted_shapes.append(
                    _FittedShape(
                        placement_index=idx,
                        set_id=set_id,
                        piece_id=pl.piece_id,
                        is_circle=True,
                        bbox=(cx - r, cy - r, cx + r, cy + r),
                        center=(cx, cy),
                        radius=r,
                    )
                )
            else:
                if pl.vertices is None or pl.center is not None:
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': polygon must provide 'vertices' only."
                    )
                    continue
                assert spec.vertices is not None
                if len(pl.vertices) != len(spec.vertices):
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': expected {len(spec.vertices)} "
                        f"vertices, got {len(pl.vertices)}."
                    )
                    continue

                if not all(math.isfinite(x) and math.isfinite(y) for x, y in pl.vertices):
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': polygon vertices contain NaN or Inf."
                    )
                    continue

                fitted_verts, max_err = fit_rigid_transform(spec.vertices, pl.vertices)
                if max_err > EPSILON:
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': rigid transform error "
                        f"{max_err:.9f} mm exceeds tolerance {EPSILON}."
                    )

                out_of_bounds = any(
                    x < -EPSILON
                    or x > instance.length + EPSILON
                    or y < -EPSILON
                    or y > instance.width + EPSILON
                    for x, y in fitted_verts
                )
                if out_of_bounds:
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': polygon exceeds sheet "
                        f"[0, {instance.length}] x [0, {instance.width}]."
                    )

                poly = ShapelyPolygon(fitted_verts)
                if not poly.is_valid:
                    invalid_sets.add(set_id)
                    errors.append(
                        f"Set {set_id}, piece '{pl.piece_id}': fitted polygon is geometrically invalid."
                    )
                    continue

                xs = [v[0] for v in fitted_verts]
                ys = [v[1] for v in fitted_verts]
                fitted_shapes.append(
                    _FittedShape(
                        placement_index=idx,
                        set_id=set_id,
                        piece_id=pl.piece_id,
                        is_circle=False,
                        bbox=(min(xs), min(ys), max(xs), max(ys)),
                        fitted_vertices=fitted_verts,
                        polygon=poly,
                    )
                )

    # Pairwise gap check (>= MIN_GAP_MM - EPSILON) with AABB pruning
    gap_pairs = []
    gap_threshold = MIN_GAP_MM - EPSILON
    n_shapes = len(fitted_shapes)
    for i in range(n_shapes):
        a = fitted_shapes[i]
        ax0, ay0, ax1, ay1 = a.bbox
        for j in range(i + 1, n_shapes):
            b = fitted_shapes[j]
            bx0, by0, bx1, by1 = b.bbox
            if (
                ax1 + gap_threshold < bx0
                or bx1 + gap_threshold < ax0
                or ay1 + gap_threshold < by0
                or by1 + gap_threshold < ay0
            ):
                continue

            dist = _pairwise_distance(a, b)
            if dist < gap_threshold:
                gap_pairs.append((a.placement_index, b.placement_index))
                invalid_sets.add(a.set_id)
                invalid_sets.add(b.set_id)
                errors.append(
                    f"Gap violation ({dist:.6f} mm < {MIN_GAP_MM} mm) between "
                    f"(set {a.set_id}, '{a.piece_id}') and (set {b.set_id}, '{b.piece_id}')."
                )

    valid_set_count = len(set(by_set.keys()) - invalid_sets)
    a_set = set_total_area(instance)
    waste = sheet_area - valid_set_count * a_set
    util = (valid_set_count * a_set) / sheet_area if sheet_area > 0 else 0.0

    return CheckResult(
        valid=(len(errors) == 0),
        num_sets=valid_set_count,
        waste_area=waste,
        utilization=util,
        errors=errors,
        gap_pairs=gap_pairs,
    )


def evaluate_empty_or_basic(
    instance: ProblemInstance,
    placements: List[Placement],
) -> CheckResult:
    """Backward-compatible alias delegating to full vector check_solution."""
    return check_solution(instance, placements)


def load_placements(path: str | Path) -> List[Placement]:
    """Load placements from a solution JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "placements" not in data or not isinstance(
        data["placements"], list
    ):
        raise ValueError("Output JSON must be an object containing a 'placements' list.")
    placements: List[Placement] = []
    for item in data["placements"]:
        verts = (
            [(float(x), float(y)) for x, y in item["vertices"]]
            if "vertices" in item
            else None
        )
        center = (
            (float(item["center"][0]), float(item["center"][1]))
            if "center" in item
            else None
        )
        placements.append(
            Placement(
                set_id=int(item["set_id"]),
                piece_id=str(item["piece_id"]),
                vertices=verts,
                center=center,
            )
        )
    return placements


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate a nesting solution JSON against an input instance JSON."
    )
    parser.add_argument("input_json", type=Path, help="Path to problem input JSON")
    parser.add_argument("output_json", type=Path, help="Path to solution output JSON")
    args = parser.parse_args()

    instance = load_instance(args.input_json)
    placements = load_placements(args.output_json)
    res = check_solution(instance, placements)
    print(
        json.dumps(
            {
                "valid": res.valid,
                "n": res.num_sets,
                "WA": round(res.waste_area, 6),
                "utilization": round(res.utilization, 6),
                "errors": res.errors,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if res.valid else 1


if __name__ == "__main__":
    sys.exit(main())
