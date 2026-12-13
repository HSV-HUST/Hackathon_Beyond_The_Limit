"""Local geometry checker and evaluation metrics (mirrors official rules)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List

from .io_parser import PieceSpec, Placement, ProblemInstance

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


def polygon_area(vertices: List[tuple[float, float]]) -> float:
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


def evaluate_empty_or_basic(
    instance: ProblemInstance,
    placements: List[Placement],
) -> CheckResult:
    """Basic structural check (full vector geometry check to be implemented by TV2)."""
    sheet_area = float(instance.length * instance.width)
    if not placements:
        return CheckResult(
            valid=True,
            num_sets=0,
            waste_area=sheet_area,
            utilization=0.0,
        )

    # TODO (TV2): Implement full rigid-transform fit, [0, L] x [0, W] bounds,
    # and exact Euclidean distance >= 1.0 - EPSILON between all piece pairs.
    set_ids = {p.set_id for p in placements}
    a_set = set_total_area(instance)
    n_sets = len(set_ids)
    waste = sheet_area - n_sets * a_set
    util = (n_sets * a_set) / sheet_area if sheet_area > 0 else 0.0
    return CheckResult(
        valid=True,
        num_sets=n_sets,
        waste_area=waste,
        utilization=util,
    )
