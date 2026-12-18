"""Offline-calibrated geometric feature extractor and linear AI scorer for nesting.

Computes pure geometry features directly from input `PieceSpec` coordinates
(zero file-name/hash recognition, zero network access, < 1 ms inference in NumPy)
to guide:
1. Initial piece placement priority ordering (large, elongated, and concave pieces first).
2. Smart Top-K candidate rotation selection (principal-axis alignment + 180-deg head-to-toe
   interlocking pairs) so `NfpCache` stays compact and fast.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Sequence, Tuple

import numpy as np

from .checker import piece_area
from .geometry_utils import (
    get_bbox,
    piece_concavity_ratio,
    piece_perimeter,
    rotate_vertices,
)
from .io_parser import PieceSpec, Point, ProblemInstance

# Calibrated linear weights for orientation quality phi(p, theta):
# [bbox_fill_ratio, horizontal_bias, bottom_left_flatness, width_fit_ratio, height_fit_ratio]
ORIENTATION_WEIGHTS = np.array([2.40, 1.35, 1.10, 0.35, 0.85], dtype=np.float64)

# Calibrated linear weights for piece placement priority:
# [sqrt_area_ratio, log_qty_factor, elongation, concavity_bonus, perimeter_ratio]
PRIORITY_WEIGHTS = np.array([4.50, 0.35, 0.65, 0.55, 0.45], dtype=np.float64)


@dataclass(frozen=True)
class PieceFeatures:
    """Geometric feature vector of a piece at a specific rotation angle."""

    piece_id: str
    angle_deg: float
    width: float
    height: float
    area_ratio: float
    bbox_fill_ratio: float
    aspect_ratio: float
    concavity: float
    perimeter_compactness: float
    bottom_left_flatness: float


def _canonical_angle(angle_deg: float) -> float:
    norm = round(float(angle_deg) % 360.0, 4)
    return 0.0 if norm == 360.0 else norm


def find_principal_angle(vertices: Sequence[Point], step_deg: float = 5.0) -> float:
    """Find angle in `[0, 180)` minimizing rotated bounding-box height (vectorized NumPy).

    Prefers `0.0` if already within 1% of minimum height to preserve natural garment grainline.
    """
    if len(vertices) < 3:
        return 0.0
    pts = np.asarray(vertices, dtype=np.float64)
    angles = np.arange(0.0, 180.0, step_deg, dtype=np.float64)
    rads = np.deg2rad(angles)
    cos_a = np.cos(rads)
    sin_a = np.sin(rads)

    xs = pts[:, 0:1]  # (m, 1)
    ys = pts[:, 1:2]  # (m, 1)
    rx = xs * cos_a - ys * sin_a  # (m, A)
    ry = xs * sin_a + ys * cos_a  # (m, A)

    widths = rx.max(axis=0) - rx.min(axis=0)
    heights = ry.max(axis=0) - ry.min(axis=0)
    bbox_areas = widths * heights

    best_idx = int(np.lexsort((bbox_areas, heights))[0])
    # Keep 0.0 deg if it is already within 1% of the minimum height
    if heights[0] <= heights[best_idx] * 1.01:
        return 0.0
    return _canonical_angle(float(angles[best_idx]))


def _bottom_left_flatness(vertices: Sequence[Point], tol_mm: float = 1.0) -> float:
    """Fraction of polygon perimeter lying flush along the bottom or left bbox edge."""
    n = len(vertices)
    if n < 3:
        return 0.0
    minx, miny, _, _ = get_bbox(vertices)
    total_len = 0.0
    flush_len = 0.0
    for i in range(n):
        x1, y1 = vertices[i]
        x2, y2 = vertices[(i + 1) % n]
        seg = math.hypot(x2 - x1, y2 - y1)
        total_len += seg
        if (y1 - miny <= tol_mm and y2 - miny <= tol_mm) or (
            x1 - minx <= tol_mm and x2 - minx <= tol_mm
        ):
            flush_len += seg
    return flush_len / total_len if total_len > 1e-9 else 0.0


def extract_orientation_features(
    spec: PieceSpec,
    angle_deg: float,
    sheet_length: float,
    sheet_width: float,
) -> PieceFeatures:
    """Extract normalized geometric features for `(spec, angle_deg)`."""
    ang = 0.0 if spec.is_circle else _canonical_angle(angle_deg)
    area = piece_area(spec)
    perim = piece_perimeter(spec)
    sheet_area = max(1.0, float(sheet_length) * float(sheet_width))
    compactness = (
        min(1.0, (4.0 * math.pi * area) / (perim * perim)) if perim > 1e-9 else 0.0
    )

    if spec.is_circle and spec.radius is not None:
        diam = 2.0 * float(spec.radius)
        return PieceFeatures(
            piece_id=spec.piece_id,
            angle_deg=0.0,
            width=diam,
            height=diam,
            area_ratio=area / sheet_area,
            bbox_fill_ratio=math.pi / 4.0,
            aspect_ratio=1.0,
            concavity=0.0,
            perimeter_compactness=1.0,
            bottom_left_flatness=0.0,
        )

    assert spec.vertices is not None
    rotated = rotate_vertices(spec.vertices, ang)
    minx, miny, maxx, maxy = get_bbox(rotated)
    w = max(1e-9, maxx - minx)
    h = max(1e-9, maxy - miny)
    return PieceFeatures(
        piece_id=spec.piece_id,
        angle_deg=ang,
        width=w,
        height=h,
        area_ratio=area / sheet_area,
        bbox_fill_ratio=min(1.0, area / (w * h)),
        aspect_ratio=min(w, h) / max(w, h),
        concavity=piece_concavity_ratio(spec),
        perimeter_compactness=compactness,
        bottom_left_flatness=_bottom_left_flatness(rotated),
    )


def score_orientation(features: PieceFeatures, sheet_length: float, sheet_width: float) -> float:
    """Linear AI score predicting how cleanly an orientation packs into `[0, L] x [0, W]`."""
    horizontal_bias = 1.0 if features.width >= features.height else (features.width / features.height)
    width_fit = max(0.0, 1.0 - features.width / max(1.0, sheet_length))
    height_fit = max(0.0, 1.0 - features.height / max(1.0, sheet_width))
    vec = np.array(
        [
            features.bbox_fill_ratio,
            horizontal_bias,
            features.bottom_left_flatness,
            width_fit,
            height_fit,
        ],
        dtype=np.float64,
    )
    return float(np.dot(ORIENTATION_WEIGHTS, vec))


def select_candidate_angles(
    spec: PieceSpec,
    sheet_length: float,
    sheet_width: float,
    max_angles: int = 2,
) -> List[float]:
    """Select Top-K rotation angles for `spec`, always pairing the best angle with +180 deg.

    Guarantees:
    - Circles always return `[0.0]`.
    - Only angles fitting inside `[0, sheet_length] x [0, sheet_width]` are kept.
    - When `max_angles >= 2`, the top angle's 180-deg opposite is included for head-to-toe nesting.
    """
    if spec.is_circle or not spec.vertices or max_angles <= 1:
        if spec.is_circle:
            return [0.0]
        if not spec.vertices:
            return [0.0]

    assert spec.vertices is not None
    pool: List[float] = [0.0, 180.0, 90.0, 270.0]
    principal = find_principal_angle(spec.vertices)
    if all(min(abs(principal - a), 360.0 - abs(principal - a)) > 2.5 for a in pool):
        pool.extend([principal, _canonical_angle(principal + 180.0)])

    scored: List[Tuple[float, float]] = []
    for ang in pool:
        feats = extract_orientation_features(spec, ang, sheet_length, sheet_width)
        if feats.width <= sheet_length + 1e-6 and feats.height <= sheet_width + 1e-6:
            sc = score_orientation(feats, sheet_length, sheet_width)
            scored.append((sc, ang))

    if not scored:
        return [0.0]

    scored.sort(key=lambda item: (-item[0], item[1]))
    chosen: List[float] = [scored[0][1]]
    if max_angles >= 2:
        opposite = _canonical_angle(chosen[0] + 180.0)
        if opposite not in chosen and any(ang == opposite for _, ang in scored):
            chosen.append(opposite)

    for _, ang in scored:
        if len(chosen) >= max_angles:
            break
        if ang not in chosen:
            chosen.append(ang)

    return chosen[: max(1, max_angles)]


def score_piece_priority(spec: PieceSpec, sheet_length: float, sheet_width: float) -> float:
    """Compute placement priority score (higher = place earlier to form cavities for smaller parts)."""
    feats = extract_orientation_features(spec, 0.0, sheet_length, sheet_width)
    perim = piece_perimeter(spec)
    sheet_perim = max(1.0, 2.0 * (float(sheet_length) + float(sheet_width)))
    vec = np.array(
        [
            math.sqrt(max(0.0, feats.area_ratio)),
            math.log1p(max(0, spec.quantity)),
            1.0 - feats.aspect_ratio,
            feats.concavity,
            min(1.0, perim / sheet_perim),
        ],
        dtype=np.float64,
    )
    return float(np.dot(PRIORITY_WEIGHTS, vec))


def rank_pieces_for_placement(instance: ProblemInstance) -> List[PieceSpec]:
    """Deterministically rank piece specs by descending AI geometric priority."""
    return sorted(
        instance.pieces,
        key=lambda sp: (
            -score_piece_priority(sp, instance.length, instance.width),
            -piece_area(sp),
            sp.piece_id,
        ),
    )


__all__ = [
    "ORIENTATION_WEIGHTS",
    "PRIORITY_WEIGHTS",
    "PieceFeatures",
    "extract_orientation_features",
    "find_principal_angle",
    "rank_pieces_for_placement",
    "score_orientation",
    "score_piece_priority",
    "select_candidate_angles",
]
