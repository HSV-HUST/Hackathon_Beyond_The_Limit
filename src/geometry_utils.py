"""Shared vector geometry utilities for 2D irregular nesting (BLF, NFP, Metaheuristics).

Provides:
- Exact CCW rotation, translation, bounding-box normalization, centroid, perimeter, concavity.
- Precomputed `RotatedPiece` with outer-guaranteed safety buffer (`half_gap >= 0.502 mm`)
  so non-intersecting buffered shapes ALWAYS satisfy true Euclidean gap >= 1.0 mm.
- Fast `SheetCollisionIndex` using AABB pruning + Shapely prepared geometries.
- Direct conversion to `Placement` formatted to >= 9 decimal places for `src/checker.py`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from shapely import affinity
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.prepared import PreparedGeometry, prep

from .checker import piece_area
from .io_parser import PieceSpec, Placement, Point

# Default half-gap (mm): 2 * 0.502 = 1.004 mm > 1.0 mm cutting kerf.
# Combined with outer-circumscribed arc inflation, true distance is strictly > 1.0 mm.
DEFAULT_HALF_GAP_MM = 0.502
DEFAULT_QUAD_SEGS = 16


def rotate_vertices(vertices: Sequence[Point], angle_deg: float) -> List[Point]:
    """Rotate 2D points counter-clockwise around (0, 0) by `angle_deg` degrees.

    Preserves vertex count and CCW ordering (never reflects/flips).
    """
    if angle_deg % 90.0 == 0.0:
        quarter = int(angle_deg / 90.0) % 4
        if quarter == 0:
            return [(float(x), float(y)) for x, y in vertices]
        if quarter == 1:
            return [(-float(y), float(x)) for x, y in vertices]
        if quarter == 2:
            return [(-float(x), -float(y)) for x, y in vertices]
        return [(float(y), -float(x)) for x, y in vertices]
    rad = math.radians(angle_deg)
    cos_t = math.cos(rad)
    sin_t = math.sin(rad)
    return [
        (cos_t * x - sin_t * y, sin_t * x + cos_t * y)
        for x, y in vertices
    ]


def translate_vertices(
    vertices: Sequence[Point],
    dx: float,
    dy: float,
    precision: Optional[int] = None,
) -> List[Point]:
    """Translate 2D points by `(dx, dy)`, optionally rounding to `precision` decimals."""
    if precision is None:
        return [(x + dx, y + dy) for x, y in vertices]
    return [
        (round(x + dx, precision), round(y + dy, precision))
        for x, y in vertices
    ]


def transform_vertices(
    vertices: Sequence[Point],
    angle_deg: float,
    dx: float = 0.0,
    dy: float = 0.0,
    precision: Optional[int] = None,
) -> List[Point]:
    """Rotate points CCW around (0, 0) by `angle_deg` then translate by `(dx, dy)`."""
    rotated = rotate_vertices(vertices, angle_deg)
    return translate_vertices(rotated, dx, dy, precision=precision)


def get_bbox(vertices: Sequence[Point]) -> Tuple[float, float, float, float]:
    """Return `(minx, miny, maxx, maxy)` axis-aligned bounding box of `vertices`."""
    if not vertices:
        raise ValueError("Cannot compute bounding box of empty vertex sequence.")
    xs = [p[0] for p in vertices]
    ys = [p[1] for p in vertices]
    return (min(xs), min(ys), max(xs), max(ys))


def normalize_vertices(
    vertices: Sequence[Point],
) -> Tuple[List[Point], Tuple[float, float]]:
    """Shift `vertices` so their bounding-box lower-left corner lies at `(0, 0)`.

    Returns `(normalized_vertices, (minx, miny))`.
    """
    minx, miny, _, _ = get_bbox(vertices)
    norm = [(x - minx, y - miny) for x, y in vertices]
    return norm, (minx, miny)


def get_centroid(vertices: Sequence[Point]) -> Point:
    """Return area-weighted centroid `(cx, cy)` of a simple polygon (shoelace formula)."""
    n = len(vertices)
    if n == 0:
        raise ValueError("Cannot compute centroid of empty vertex sequence.")
    if n < 3:
        return (
            sum(p[0] for p in vertices) / n,
            sum(p[1] for p in vertices) / n,
        )

    area2 = 0.0
    cx_acc = 0.0
    cy_acc = 0.0
    for i in range(n):
        x1, y1 = vertices[i]
        x2, y2 = vertices[(i + 1) % n]
        cross = x1 * y2 - x2 * y1
        area2 += cross
        cx_acc += (x1 + x2) * cross
        cy_acc += (y1 + y2) * cross

    if abs(area2) < 1e-12:
        return (
            sum(p[0] for p in vertices) / n,
            sum(p[1] for p in vertices) / n,
        )
    factor = 1.0 / (3.0 * area2)
    return (cx_acc * factor, cy_acc * factor)


def piece_perimeter(spec: PieceSpec) -> float:
    """Return perimeter of `spec` in mm (useful for piece-ordering heuristics)."""
    if spec.is_circle and spec.radius is not None:
        return 2.0 * math.pi * float(spec.radius)
    if spec.vertices:
        n = len(spec.vertices)
        total = 0.0
        for i in range(n):
            x1, y1 = spec.vertices[i]
            x2, y2 = spec.vertices[(i + 1) % n]
            total += math.hypot(x2 - x1, y2 - y1)
        return total
    return 0.0


def piece_concavity_ratio(spec: PieceSpec) -> float:
    """Return concavity ratio `(hull_area - area) / hull_area` in `[0.0, 1.0)`.

    Circles and convex polygons return `0.0`; deeply concave pieces return higher values.
    """
    if spec.is_circle or not spec.vertices or len(spec.vertices) < 4:
        return 0.0
    poly = ShapelyPolygon(spec.vertices)
    hull_area = float(poly.convex_hull.area)
    if hull_area <= 1e-12:
        return 0.0
    area = piece_area(spec)
    return max(0.0, (hull_area - area) / hull_area)


@dataclass(frozen=True)
class RotatedPiece:
    """Precomputed representation of a `PieceSpec` rotated by `angle_deg` and normalized to `(0, 0)`.

    Placing at `(dx, dy)` puts the piece's axis-aligned bounding-box lower-left corner at `(dx, dy)`.
    """

    spec: PieceSpec
    angle_deg: float
    width: float
    height: float
    half_gap: float
    norm_vertices: Optional[List[Point]]
    norm_center: Optional[Point]
    buffered_at_origin: ShapelyPolygon
    buf_bbox_at_origin: Tuple[float, float, float, float]


def prepare_rotated_piece(
    spec: PieceSpec,
    angle_deg: float = 0.0,
    half_gap: float = DEFAULT_HALF_GAP_MM,
    quad_segs: int = DEFAULT_QUAD_SEGS,
) -> RotatedPiece:
    """Precompute normalized geometry and outer-safe buffered polygon at `(0, 0)`.

    Because `Shapely.buffer` inscribes circular arcs with `4 * quad_segs` segments,
    we divide the buffer radius by `cos(pi / (4 * quad_segs))` so the discrete buffer
    strictly circumscribes the exact Minkowski offset of radius `half_gap`.
    """
    if half_gap < 0.5:
        raise ValueError(
            f"half_gap ({half_gap} mm) must be >= 0.5 mm to guarantee >= 1.0 mm piece clearance."
        )
    if quad_segs < 4:
        raise ValueError("quad_segs must be >= 4.")

    arc_outer_scale = 1.0 / math.cos(math.pi / (4.0 * quad_segs))

    if spec.is_circle:
        if spec.radius is None:
            raise ValueError(f"Circle piece '{spec.piece_id}' is missing radius.")
        r = float(spec.radius)
        outer_radius = (r + half_gap) * arc_outer_scale
        buffered = ShapelyPoint(r, r).buffer(outer_radius, quad_segs=max(quad_segs, 32))
        return RotatedPiece(
            spec=spec,
            angle_deg=0.0,
            width=2.0 * r,
            height=2.0 * r,
            half_gap=half_gap,
            norm_vertices=None,
            norm_center=(r, r),
            buffered_at_origin=buffered,
            buf_bbox_at_origin=buffered.bounds,
        )

    if not spec.vertices:
        raise ValueError(f"Polygon piece '{spec.piece_id}' is missing vertices.")

    rotated = rotate_vertices(spec.vertices, angle_deg)
    norm_verts, _ = normalize_vertices(rotated)
    _, _, maxx, maxy = get_bbox(norm_verts)

    poly = ShapelyPolygon(norm_verts)
    outer_half_gap = half_gap * arc_outer_scale
    buffered = poly.buffer(outer_half_gap, quad_segs=quad_segs)

    return RotatedPiece(
        spec=spec,
        angle_deg=float(angle_deg),
        width=maxx,
        height=maxy,
        half_gap=half_gap,
        norm_vertices=norm_verts,
        norm_center=None,
        buffered_at_origin=buffered,
        buf_bbox_at_origin=buffered.bounds,
    )


def fits_in_sheet(
    rot_piece: RotatedPiece,
    dx: float,
    dy: float,
    sheet_length: float,
    sheet_width: float,
    margin: float = 0.0,
) -> bool:
    """O(1) check whether `rot_piece` placed at `(dx, dy)` lies inside `[0, L] x [0, W]`.

    Note: The 1 mm cutting kerf does NOT apply between pieces and the fabric boundary.
    """
    return (
        dx >= margin
        and dy >= margin
        and (dx + rot_piece.width) <= (sheet_length - margin)
        and (dy + rot_piece.height) <= (sheet_width - margin)
    )


def build_placement(
    set_id: int,
    rot_piece: RotatedPiece,
    dx: float,
    dy: float,
    precision: int = 9,
) -> Placement:
    """Create a `Placement` at `(dx, dy)` ready for `dump_placements` and `check_solution`."""
    if rot_piece.spec.is_circle:
        assert rot_piece.norm_center is not None
        cx = round(rot_piece.norm_center[0] + dx, precision)
        cy = round(rot_piece.norm_center[1] + dy, precision)
        return Placement(
            set_id=int(set_id),
            piece_id=rot_piece.spec.piece_id,
            center=(cx, cy),
        )

    assert rot_piece.norm_vertices is not None
    verts = translate_vertices(rot_piece.norm_vertices, dx, dy, precision=precision)
    return Placement(
        set_id=int(set_id),
        piece_id=rot_piece.spec.piece_id,
        vertices=verts,
    )


@dataclass
class _IndexedObstacle:
    bbox: Tuple[float, float, float, float]
    buffered_poly: ShapelyPolygon
    prepared: PreparedGeometry


class SheetCollisionIndex:
    """Fast collision & sheet-bounds checker for incremental placement (BLF / Local Search)."""

    def __init__(self, sheet_length: float, sheet_width: float, sheet_margin: float = 0.0) -> None:
        self.sheet_length = float(sheet_length)
        self.sheet_width = float(sheet_width)
        self.sheet_margin = float(sheet_margin)
        self._obstacles: List[_IndexedObstacle] = []

    def __len__(self) -> int:
        return len(self._obstacles)

    def clear(self) -> None:
        """Remove all placed obstacles."""
        self._obstacles.clear()

    def pop(self) -> None:
        """Undo the most recent `insert` (useful for backtracking / Beam Search)."""
        self._obstacles.pop()

    def can_place(self, rot_piece: RotatedPiece, dx: float, dy: float) -> bool:
        """Return `True` iff `rot_piece` at `(dx, dy)` fits in the sheet and keeps >= 1 mm gap."""
        if not fits_in_sheet(
            rot_piece,
            dx,
            dy,
            self.sheet_length,
            self.sheet_width,
            margin=self.sheet_margin,
        ):
            return False

        bx0, by0, bx1, by1 = rot_piece.buf_bbox_at_origin
        cand_minx = bx0 + dx
        cand_miny = by0 + dy
        cand_maxx = bx1 + dx
        cand_maxy = by1 + dy

        candidate_poly: Optional[ShapelyPolygon] = None
        for obs in self._obstacles:
            ox0, oy0, ox1, oy1 = obs.bbox
            if cand_maxx < ox0 or ox1 < cand_minx or cand_maxy < oy0 or oy1 < cand_miny:
                continue
            if candidate_poly is None:
                candidate_poly = affinity.translate(
                    rot_piece.buffered_at_origin, xoff=dx, yoff=dy
                )
            if obs.prepared.intersects(candidate_poly):
                return False

        return True

    def insert(self, rot_piece: RotatedPiece, dx: float, dy: float) -> None:
        """Record `rot_piece` placed at `(dx, dy)` as a new obstacle."""
        placed_buf = affinity.translate(rot_piece.buffered_at_origin, xoff=dx, yoff=dy)
        bx0, by0, bx1, by1 = rot_piece.buf_bbox_at_origin
        bbox = (bx0 + dx, by0 + dy, bx1 + dx, by1 + dy)
        self._obstacles.append(
            _IndexedObstacle(
                bbox=bbox,
                buffered_poly=placed_buf,
                prepared=prep(placed_buf),
            )
        )
