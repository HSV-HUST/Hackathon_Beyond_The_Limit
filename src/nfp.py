"""No-Fit Polygon (NFP) mathematical core and caching engine for 2D irregular nesting.

Implements:
- `convex_decompose`: Constrained Delaunay triangulation + O(1)-turn Hertel-Mehlhorn
  greedy diagonal removal to partition any simple (possibly concave) polygon into convex parts.
- `minkowski_sum_convex`: Exact O(p + q) counter-clockwise edge-angle merge for two convex polygons.
- `NfpCache`: Lazy, rotation-aware NFP cache handling all 4 shape combinations
  (Polygon-Polygon, Polygon-Circle, Circle-Polygon, Circle-Circle) with outer-circumscribed
  kerf inflation so every point outside `interior(NFP)` guarantees true Euclidean clearance >= 1.0 mm.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple, Union

from shapely import affinity, constrained_delaunay_triangles, unary_union
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiLineString,
    MultiPoint,
    MultiPolygon,
)
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.geometry import box as shapely_box
from shapely.geometry.base import BaseGeometry

from .geometry_utils import (
    DEFAULT_HALF_GAP_MM,
    RotatedPiece,
    SheetCollisionIndex,
    get_bbox,
    normalize_vertices,
    prepare_rotated_piece,
    rotate_vertices,
)
from .io_parser import PieceSpec, Point

# Extra 1-micron margin above 2 * half_gap so NFP boundary candidates
# never graze `SheetCollisionIndex` buffers due to floating-point rounding.
DEFAULT_NFP_EXTRA_MARGIN_MM = 1e-3
DEFAULT_NFP_QUAD_SEGS = 8
CIRCLE_NFP_QUAD_SEGS = 32

PolygonInput = Union[ShapelyPolygon, Sequence[Point]]
NfpCacheKey = Tuple[str, float, str, float]


def _signed_area2(coords: Sequence[Point]) -> float:
    """Return twice the signed area of a closed ring (positive iff CCW)."""
    n = len(coords)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = coords[i]
        x2, y2 = coords[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return acc


def _clean_ccw_ring(coords: Sequence[Point], collinear_eps: float = 1e-11) -> List[Point]:
    """Return a duplicate-free, strictly non-collinear CCW vertex ring."""
    pts: List[Point] = [(float(x), float(y)) for x, y in coords]
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1e-12:
        pts.pop()

    # Remove consecutive duplicates
    dedup: List[Point] = []
    for p in pts:
        if not dedup or math.hypot(p[0] - dedup[-1][0], p[1] - dedup[-1][1]) > 1e-12:
            dedup.append(p)
    if len(dedup) >= 2 and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) <= 1e-12:
        dedup.pop()

    if len(dedup) < 3:
        return dedup

    if _signed_area2(dedup) < 0.0:
        dedup.reverse()

    # Strip collinear vertices
    cleaned: List[Point] = []
    m = len(dedup)
    for i in range(m):
        prev_p = dedup[(i - 1) % m]
        curr_p = dedup[i]
        next_p = dedup[(i + 1) % m]
        ux, uy = curr_p[0] - prev_p[0], curr_p[1] - prev_p[1]
        vx, vy = next_p[0] - curr_p[0], next_p[1] - curr_p[1]
        cross = ux * vy - uy * vx
        dot = ux * vx + uy * vy
        # Drop if collinear along the same direction (180-deg flat vertex) or zero-length spike
        if abs(cross) <= collinear_eps * max(1.0, math.hypot(ux, uy) * math.hypot(vx, vy)):
            if dot >= 0.0:
                continue
        cleaned.append(curr_p)

    return cleaned if len(cleaned) >= 3 else dedup


def _extract_ring(poly: PolygonInput) -> List[Point]:
    """Extract cleaned CCW exterior vertex list from a ShapelyPolygon or point sequence."""
    if isinstance(poly, ShapelyPolygon):
        if poly.is_empty:
            return []
        return _clean_ccw_ring(list(poly.exterior.coords)[:-1])
    return _clean_ccw_ring(poly)


def _is_ccw_convex(ring: Sequence[Point], tol: float = 1e-9) -> bool:
    """Return True iff `ring` is a CCW convex polygon."""
    n = len(ring)
    if n < 3:
        return False
    for i in range(n):
        ax, ay = ring[i]
        bx, by = ring[(i + 1) % n]
        cx, cy = ring[(i + 2) % n]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if cross < -tol:
            return False
    return True


def convex_decompose(polygon: PolygonInput) -> List[List[Point]]:
    """Partition a simple polygon into convex CCW polygons (Delaunay + Hertel-Mehlhorn).

    1. Fast path: if `polygon` is already convex, returns `[ring]` immediately.
    2. Triangulates via `shapely.constrained_delaunay_triangles`.
    3. Greedily removes shared internal diagonals whenever the two joined local turns
       remain convex (Hertel-Mehlhorn theorem: at most 4x optimal convex partition count).
    """
    ring = _extract_ring(polygon)
    if len(ring) < 3:
        raise ValueError("Polygon must have at least 3 non-collinear vertices.")

    if _is_ccw_convex(ring):
        return [ring]

    shapely_poly = (
        polygon if isinstance(polygon, ShapelyPolygon) else ShapelyPolygon(ring)
    )
    if not shapely_poly.is_valid:
        shapely_poly = shapely_poly.buffer(0)

    tri_collection = constrained_delaunay_triangles(shapely_poly)
    parts: List[List[Point]] = []
    for geom in getattr(tri_collection, "geoms", [tri_collection]):
        if not isinstance(geom, ShapelyPolygon) or geom.area <= 1e-9:
            continue
        # Guard against rare Delaunay slivers outside concave boundary
        if not shapely_poly.covers(geom.representative_point()):
            continue
        tri_ring = _clean_ccw_ring(list(geom.exterior.coords)[:-1])
        if len(tri_ring) >= 3:
            parts.append(tri_ring)

    if not parts:
        # Fallback to convex hull only if triangulation unexpectedly degenerates
        hull_ring = _clean_ccw_ring(list(shapely_poly.convex_hull.exterior.coords)[:-1])
        return [hull_ring]

    def _edge_key(p1: Point, p2: Point) -> Tuple[int, int, int, int]:
        return (
            round(p1[0] * 1_000_000),
            round(p1[1] * 1_000_000),
            round(p2[0] * 1_000_000),
            round(p2[1] * 1_000_000),
        )

    # Hertel-Mehlhorn greedy diagonal merging
    changed = True
    while changed and len(parts) > 1:
        changed = False
        edge_owner: Dict[Tuple[int, int, int, int], Tuple[int, int]] = {}
        for p_idx, poly_pts in enumerate(parts):
            m = len(poly_pts)
            for e_idx in range(m):
                u = poly_pts[e_idx]
                v = poly_pts[(e_idx + 1) % m]
                rev_key = _edge_key(v, u)
                if rev_key in edge_owner:
                    q_idx, q_e_idx = edge_owner[rev_key]
                    if q_idx == p_idx:
                        continue
                    q_pts = parts[q_idx]
                    mq = len(q_pts)
                    # q has edge u -> v at q_e_idx: q_pts[q_e_idx] == u, q_pts[(q_e_idx+1)%mq] == v
                    # p has edge v -> u at e_idx:   poly_pts[e_idx] == v, poly_pts[(e_idx+1)%m] == u
                    # Check convexity at joint vertex u and joint vertex v in O(1):
                    u_prev = q_pts[(q_e_idx - 1) % mq]
                    u_curr = q_pts[q_e_idx]
                    u_next = poly_pts[(e_idx + 2) % m]

                    v_prev = poly_pts[(e_idx - 1) % m]
                    v_curr = poly_pts[e_idx]
                    v_next = q_pts[(q_e_idx + 2) % mq]

                    cross_u = (u_curr[0] - u_prev[0]) * (u_next[1] - u_curr[1]) - (
                        u_curr[1] - u_prev[1]
                    ) * (u_next[0] - u_curr[0])
                    cross_v = (v_curr[0] - v_prev[0]) * (v_next[1] - v_curr[1]) - (
                        v_curr[1] - v_prev[1]
                    ) * (v_next[0] - v_curr[0])

                    if cross_u >= -1e-9 and cross_v >= -1e-9:
                        # Concatenate CCW chains around shared edge (u, v)
                        q_rotated = q_pts[q_e_idx:] + q_pts[:q_e_idx]  # [u, v, ...]
                        p_rotated = poly_pts[e_idx:] + poly_pts[:e_idx]  # [v, u, ...]
                        merged_raw = [q_rotated[0]] + p_rotated[2:] + q_rotated[1:]
                        merged_clean = _clean_ccw_ring(merged_raw)
                        if len(merged_clean) >= 3 and _is_ccw_convex(merged_clean):
                            parts[q_idx] = merged_clean
                            parts.pop(p_idx)
                            changed = True
                            break
                else:
                    edge_owner[_edge_key(u, v)] = (p_idx, e_idx)
            if changed:
                break

    return parts


def _half_plane_rank(dx: float, dy: float) -> int:
    """Return 0 for vectors with polar angle in [0, pi), 1 for [pi, 2*pi)."""
    if dy > 0.0 or (dy == 0.0 and dx >= 0.0):
        return 0
    return 1


def _reorder_from_bottom_left(ring: Sequence[Point]) -> List[Point]:
    """Cyclically shift CCW convex ring so vertex 0 has minimal `(y, x)`."""
    start = min(range(len(ring)), key=lambda i: (ring[i][1], ring[i][0]))
    return list(ring[start:]) + list(ring[:start])


def minkowski_sum_convex(poly_a: PolygonInput, poly_b: PolygonInput) -> ShapelyPolygon:
    """Compute exact Minkowski sum `A (+) B` of two convex polygons in `O(p + q)` time."""
    ring_a = _extract_ring(poly_a)
    ring_b = _extract_ring(poly_b)
    if len(ring_a) < 3 or len(ring_b) < 3:
        raise ValueError("Both inputs to minkowski_sum_convex must have >= 3 vertices.")

    a = _reorder_from_bottom_left(ring_a)
    b = _reorder_from_bottom_left(ring_b)
    n = len(a)
    m = len(b)

    result: List[Point] = []
    i = 0
    j = 0
    while i < n or j < m:
        pa = a[i % n]
        pb = b[j % m]
        result.append((pa[0] + pb[0], pa[1] + pb[1]))

        if i == n:
            j += 1
            continue
        if j == m:
            i += 1
            continue

        na = a[(i + 1) % n]
        nb = b[(j + 1) % m]
        ax, ay = na[0] - pa[0], na[1] - pa[1]
        bx, by = nb[0] - pb[0], nb[1] - pb[1]

        ha = _half_plane_rank(ax, ay)
        hb = _half_plane_rank(bx, by)
        if ha < hb:
            i += 1
        elif hb < ha:
            j += 1
        else:
            cross = ax * by - ay * bx
            len_prod = max(1.0, math.hypot(ax, ay) * math.hypot(bx, by))
            if cross > 1e-11 * len_prod:
                i += 1
            elif cross < -1e-11 * len_prod:
                j += 1
            else:
                i += 1
                j += 1

    return ShapelyPolygon(result)


class NfpCache:
    """Lazy cache of outer-safe No-Fit Polygons for arbitrary piece & rotation pairs.

    For stationary `rot_a` placed at `(x_a, y_a)` and orbiting `rot_b` placed at `(x_b, y_b)`:
    let `nfp_0 = cache.get_nfp(rot_a, rot_b)`. Any `(x_b, y_b)` NOT strictly inside
    `translate(nfp_0, x_a, y_a)` (including points ON the boundary of `nfp_0`) is guaranteed
    to satisfy true Euclidean clearance `>= 2 * half_gap + extra_margin > 1.0 mm`.

    Note: Keys are scoped by `piece_id`, so create a fresh `NfpCache` per `ProblemInstance`.
    """

    def __init__(
        self,
        half_gap: float = DEFAULT_HALF_GAP_MM,
        extra_margin: float = DEFAULT_NFP_EXTRA_MARGIN_MM,
        quad_segs: int = DEFAULT_NFP_QUAD_SEGS,
    ) -> None:
        if half_gap < 0.5:
            raise ValueError(f"half_gap ({half_gap}) must be >= 0.5 mm.")
        if extra_margin < 0.0:
            raise ValueError("extra_margin must be >= 0.0.")
        if quad_segs < 4:
            raise ValueError("quad_segs must be >= 4.")

        self.half_gap = float(half_gap)
        self.extra_margin = float(extra_margin)
        self.quad_segs = int(quad_segs)
        self.gap_distance = 2.0 * self.half_gap + self.extra_margin

        self._base_convex_parts: Dict[str, List[List[Point]]] = {}
        self._rotated_piece_cache: Dict[Tuple[str, float], RotatedPiece] = {}
        self._nfp_cache: Dict[NfpCacheKey, BaseGeometry] = {}
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        return len(self._nfp_cache)

    @staticmethod
    def normalize_angle(angle_deg: float) -> float:
        """Canonicalize angle into `[0.0, 360.0)` rounded to 4 decimal places."""
        norm = round(float(angle_deg) % 360.0, 4)
        return 0.0 if norm == 360.0 else norm

    def get_rotated_piece(self, spec: PieceSpec, angle_deg: float = 0.0) -> RotatedPiece:
        """Return cached `RotatedPiece` for `(spec, angle_deg)`."""
        ang = 0.0 if spec.is_circle else self.normalize_angle(angle_deg)
        key = (spec.piece_id, ang)
        cached = self._rotated_piece_cache.get(key)
        if cached is not None:
            return cached
        rot = prepare_rotated_piece(spec, angle_deg=ang, half_gap=self.half_gap)
        self._rotated_piece_cache[key] = rot
        return rot

    def get_convex_parts_at_zero(self, spec: PieceSpec) -> List[List[Point]]:
        """Decompose polygon `spec` once at 0 deg and cache its convex parts."""
        if spec.is_circle or not spec.vertices:
            return []
        parts = self._base_convex_parts.get(spec.piece_id)
        if parts is None:
            parts = convex_decompose(spec.vertices)
            self._base_convex_parts[spec.piece_id] = parts
        return parts

    def _transformed_convex_parts(
        self,
        spec: PieceSpec,
        angle_deg: float,
        negate: bool = False,
    ) -> List[List[Point]]:
        """Rotate cached 0-deg convex parts into normalized `RotatedPiece` frame.

        If `negate=True`, reflects through origin `(x, y) -> (-x, -y)` (a 180-deg rotation,
        preserving CCW orientation and convexity without re-triangulating).
        """
        assert spec.vertices is not None
        base_parts = self.get_convex_parts_at_zero(spec)
        full_rotated = rotate_vertices(spec.vertices, angle_deg)
        _, (minx, miny) = normalize_vertices(full_rotated)

        transformed: List[List[Point]] = []
        for part in base_parts:
            rot_part = rotate_vertices(part, angle_deg)
            if negate:
                transformed.append([(-(x - minx), -(y - miny)) for x, y in rot_part])
            else:
                transformed.append([(x - minx, y - miny) for x, y in rot_part])
        return transformed

    def get_nfp(self, rot_a: RotatedPiece, rot_b: RotatedPiece) -> BaseGeometry:
        """Return cached outer-safe `NFP(rot_a, rot_b)` with `rot_a` stationed at `(0, 0)`."""
        ang_a = 0.0 if rot_a.spec.is_circle else self.normalize_angle(rot_a.angle_deg)
        ang_b = 0.0 if rot_b.spec.is_circle else self.normalize_angle(rot_b.angle_deg)
        key: NfpCacheKey = (rot_a.spec.piece_id, ang_a, rot_b.spec.piece_id, ang_b)

        cached = self._nfp_cache.get(key)
        if cached is not None:
            self.hits += 1
            return cached

        self.misses += 1
        nfp_geom = self._compute_nfp(rot_a, ang_a, rot_b, ang_b)
        self._nfp_cache[key] = nfp_geom
        return nfp_geom

    def get_nfp_for_specs(
        self,
        spec_a: PieceSpec,
        angle_a: float,
        spec_b: PieceSpec,
        angle_b: float,
    ) -> BaseGeometry:
        """Convenience wrapper computing/fetching NFP directly from `(PieceSpec, angle)` pairs."""
        rot_a = self.get_rotated_piece(spec_a, angle_a)
        rot_b = self.get_rotated_piece(spec_b, angle_b)
        return self.get_nfp(rot_a, rot_b)

    @staticmethod
    def _index_reach(rot: RotatedPiece) -> float:
        """Max outward reach of `rot`'s `SheetCollisionIndex` buffer beyond its true shape.

        - Polygon: buffer offset (>= half_gap), read from buffered bbox since norm minx == 0.
        - Circle: full buffered radius around the center (r + inflation), since center is (r, r).
        Deriving reach from the actual buffer keeps NFP a strict superset of the index's
        forbidden region, so every NFP-boundary candidate is accepted by `can_place`.
        """
        bx0 = rot.buf_bbox_at_origin[0]
        if rot.spec.is_circle:
            assert rot.spec.radius is not None
            return float(rot.spec.radius) - bx0
        return -bx0

    def _compute_nfp(
        self,
        rot_a: RotatedPiece,
        ang_a: float,
        rot_b: RotatedPiece,
        ang_b: float,
    ) -> BaseGeometry:
        spec_a = rot_a.spec
        spec_b = rot_b.spec
        reach_a = self._index_reach(rot_a)
        reach_b = self._index_reach(rot_b)
        # Clearance radius: never below the true 1 mm requirement, never below index reach.
        g = max(self.gap_distance, reach_a + reach_b + self.extra_margin)
        circle_scale = 1.0 / math.cos(math.pi / (4.0 * CIRCLE_NFP_QUAD_SEGS))

        # Case 1: Circle A - Circle B (reach already includes both radii)
        if spec_a.is_circle and spec_b.is_circle:
            assert spec_a.radius is not None and spec_b.radius is not None
            ra = float(spec_a.radius)
            rb = float(spec_b.radius)
            outer_r = max(ra + rb + self.gap_distance, reach_a + reach_b + self.extra_margin)
            return ShapelyPoint(ra - rb, ra - rb).buffer(
                outer_r * circle_scale, quad_segs=CIRCLE_NFP_QUAD_SEGS
            )

        # Case 2: Polygon A - Circle B (B's reference = bbox lower-left, center = +rb)
        if not spec_a.is_circle and spec_b.is_circle:
            assert rot_a.norm_vertices is not None and spec_b.radius is not None
            rb = float(spec_b.radius)
            radius = max(rb + self.gap_distance, reach_a + reach_b + self.extra_margin)
            shifted_a = affinity.translate(
                ShapelyPolygon(rot_a.norm_vertices), xoff=-rb, yoff=-rb
            )
            return shifted_a.buffer(radius * circle_scale, quad_segs=CIRCLE_NFP_QUAD_SEGS)

        # Case 3: Circle A - Polygon B
        if spec_a.is_circle and not spec_b.is_circle:
            assert spec_a.radius is not None and rot_b.norm_vertices is not None
            ra = float(spec_a.radius)
            radius = max(ra + self.gap_distance, reach_a + reach_b + self.extra_margin)
            neg_b = [(-x + ra, -y + ra) for x, y in rot_b.norm_vertices]
            return ShapelyPolygon(neg_b).buffer(
                radius * circle_scale, quad_segs=CIRCLE_NFP_QUAD_SEGS
            )

        # Case 4: Polygon A - Polygon B (concave-capable via convex decomposition + Minkowski sum)
        parts_a = self._transformed_convex_parts(spec_a, ang_a, negate=False)
        neg_parts_b = self._transformed_convex_parts(spec_b, ang_b, negate=True)

        pairwise_sums = [
            minkowski_sum_convex(ca, cb)
            for ca in parts_a
            for cb in neg_parts_b
        ]
        raw_nfp = pairwise_sums[0] if len(pairwise_sums) == 1 else unary_union(pairwise_sums)

        scale = 1.0 / math.cos(math.pi / (4.0 * self.quad_segs))
        return raw_nfp.buffer(g * scale, quad_segs=self.quad_segs)


def compute_ifp(
    rot_piece: RotatedPiece,
    sheet_length: float,
    sheet_width: float,
    margin: float = 0.0,
) -> Optional[BaseGeometry]:
    """Compute Inner-Fit Polygon (valid reference region inside `[0, L] x [0, W]`).

    Returns a `Polygon` (or degenerate `LineString`/`Point` on exact fit),
    or `None` if `rot_piece` cannot fit inside the sheet.
    """
    min_x = float(margin)
    min_y = float(margin)
    max_x = float(sheet_length) - rot_piece.width - float(margin)
    max_y = float(sheet_width) - rot_piece.height - float(margin)

    if max_x < min_x - 1e-12 or max_y < min_y - 1e-12:
        return None

    # Clamp sub-picometer negative span to exact degeneracy
    if max_x < min_x:
        max_x = min_x
    if max_y < min_y:
        max_y = min_y

    if max_x == min_x and max_y == min_y:
        return ShapelyPoint(min_x, min_y)
    if max_x == min_x or max_y == min_y:
        return LineString([(min_x, min_y), (max_x, max_y)])
    return shapely_box(min_x, min_y, max_x, max_y)


def _extract_candidate_points(geom: BaseGeometry) -> List[Point]:
    """Collect all boundary vertices from any Shapely feasible geometry (exterior & interiors)."""
    if geom.is_empty:
        return []
    if isinstance(geom, ShapelyPoint):
        return [(float(geom.x), float(geom.y))]
    if isinstance(geom, LineString):
        return [(float(x), float(y)) for x, y in geom.coords]
    if isinstance(geom, ShapelyPolygon):
        pts: List[Point] = [(float(x), float(y)) for x, y in geom.exterior.coords[:-1]]
        for interior in geom.interiors:
            pts.extend((float(x), float(y)) for x, y in interior.coords[:-1])
        return pts
    if isinstance(geom, (MultiPoint, MultiLineString, MultiPolygon, GeometryCollection)):
        pts = []
        for sub in geom.geoms:
            pts.extend(_extract_candidate_points(sub))
        return pts
    return []


@dataclass(frozen=True)
class _PlacedNfpItem:
    rot_piece: RotatedPiece
    dx: float
    dy: float


class NfpSheet:
    """NFP/IFP-based placement engine with spatial pruning and `SheetCollisionIndex` verification.

    Designed as a drop-in geometric placer for BLF, Simulated Annealing, Genetic Algorithm,
    or Beam Search solvers.
    """

    def __init__(
        self,
        sheet_length: float,
        sheet_width: float,
        cache: Optional[NfpCache] = None,
        sheet_margin: float = 0.0,
    ) -> None:
        self.sheet_length = float(sheet_length)
        self.sheet_width = float(sheet_width)
        self.sheet_margin = float(sheet_margin)
        self.cache = cache if cache is not None else NfpCache()
        self._collision_index = SheetCollisionIndex(
            self.sheet_length, self.sheet_width, sheet_margin=self.sheet_margin
        )
        self._placed: List[_PlacedNfpItem] = []

    def __len__(self) -> int:
        return len(self._placed)

    @property
    def current_max_x(self) -> float:
        """Rightmost occupied x-coordinate across currently placed pieces."""
        if not self._placed:
            return 0.0
        return max(item.dx + item.rot_piece.width for item in self._placed)

    def clear(self) -> None:
        """Remove all placed pieces (keeps `self.cache` warm across iterations)."""
        self._placed.clear()
        self._collision_index.clear()

    def pop(self) -> None:
        """Undo the most recent `insert` (for backtracking / Local Search)."""
        self._placed.pop()
        self._collision_index.pop()

    def insert(self, rot_piece: RotatedPiece, dx: float, dy: float) -> None:
        """Record `rot_piece` placed at `(dx, dy)`."""
        self._placed.append(_PlacedNfpItem(rot_piece=rot_piece, dx=float(dx), dy=float(dy)))
        self._collision_index.insert(rot_piece, dx, dy)

    def can_place(self, rot_piece: RotatedPiece, dx: float, dy: float) -> bool:
        """Verify placement via the internal `SheetCollisionIndex`."""
        return self._collision_index.can_place(rot_piece, dx, dy)

    def find_best_position(
        self,
        rot_piece: RotatedPiece,
        rule: str = "bottom_left",
        deadline: Optional[float] = None,
    ) -> Optional[Point]:
        """Find the best valid `(dx, dy)` for `rot_piece` on the feasible region `IFP \\ U NFP`.

        Supported `rule` values:
        - `"bottom_left"`: minimize `x`, then `y` (standard strip-length minimization).
        - `"bottom_up"`: minimize `y`, then `x`.
        - `"min_bound"`: minimize resulting sheet length `max(current_max_x, x + w)`, then `x`, `y`.

        If `deadline` (a `time.perf_counter()` timestamp) is reached, returns `None` early.
        """
        if deadline is not None and time.perf_counter() >= deadline:
            return None

        ifp = compute_ifp(rot_piece, self.sheet_length, self.sheet_width, self.sheet_margin)
        if ifp is None:
            return None

        min_x = self.sheet_margin
        min_y = self.sheet_margin
        max_x = max(min_x, self.sheet_length - rot_piece.width - self.sheet_margin)
        max_y = max(min_y, self.sheet_width - rot_piece.height - self.sheet_margin)

        # Fast path: empty sheet -> place directly at (min_x, min_y)
        if not self._placed:
            return (min_x, min_y) if self._collision_index.can_place(rot_piece, min_x, min_y) else None

        ifp_x0, ifp_y0, ifp_x1, ifp_y1 = ifp.bounds
        active_nfps: List[BaseGeometry] = []
        for item in self._placed:
            if deadline is not None and time.perf_counter() >= deadline:
                return None
            nfp_0 = self.cache.get_nfp(item.rot_piece, rot_piece)
            nx0, ny0, nx1, ny1 = nfp_0.bounds
            if (
                nx1 + item.dx < ifp_x0
                or nx0 + item.dx > ifp_x1
                or ny1 + item.dy < ifp_y0
                or ny0 + item.dy > ifp_y1
            ):
                continue
            active_nfps.append(affinity.translate(nfp_0, xoff=item.dx, yoff=item.dy))

        if deadline is not None and time.perf_counter() >= deadline:
            return None

        if not active_nfps:
            feasible: BaseGeometry = ifp
        else:
            forbidden = active_nfps[0] if len(active_nfps) == 1 else unary_union(active_nfps)
            if deadline is not None and time.perf_counter() >= deadline:
                return None
            feasible = ifp.difference(forbidden)

        if feasible.is_empty:
            return None

        raw_candidates = _extract_candidate_points(feasible)
        if not raw_candidates:
            return None

        # Clamp tiny floating-point edge jitter into [min_x, max_x] x [min_y, max_y]
        candidates: List[Point] = [
            (min(max(x, min_x), max_x), min(max(y, min_y), max_y))
            for x, y in raw_candidates
        ]

        if rule == "bottom_left":
            candidates.sort(key=lambda p: (p[0], p[1]))
        elif rule == "bottom_up":
            candidates.sort(key=lambda p: (p[1], p[0]))
        elif rule == "min_bound":
            cur_max_x = self.current_max_x
            w = rot_piece.width
            candidates.sort(key=lambda p: (max(cur_max_x, p[0] + w), p[0], p[1]))
        else:
            raise ValueError(
                f"Unknown placement rule '{rule}'. Expected 'bottom_left', 'bottom_up', or 'min_bound'."
            )

        for cx, cy in candidates:
            if deadline is not None and time.perf_counter() >= deadline:
                return None
            if self._collision_index.can_place(rot_piece, cx, cy):
                return (cx, cy)

        return None


__all__ = [
    "CIRCLE_NFP_QUAD_SEGS",
    "DEFAULT_NFP_EXTRA_MARGIN_MM",
    "DEFAULT_NFP_QUAD_SEGS",
    "NfpCache",
    "NfpCacheKey",
    "NfpSheet",
    "compute_ifp",
    "convex_decompose",
    "get_bbox",
    "minkowski_sum_convex",
]
