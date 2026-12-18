"""Bottom-left-fill solver for 2D irregular nesting."""

from __future__ import annotations

import time
from typing import List

from .checker import piece_area
from .geometry_utils import (
    SheetCollisionIndex,
    build_placement,
    piece_concavity_ratio,
    piece_perimeter,
    prepare_rotated_piece,
)
from .io_parser import Placement, ProblemInstance

_MAX_CACHE_POSITIONS = 500_000


def _find_position(
    index, boxes, rotations, hx, hy, max_x, max_y, deadline, exhausted, cache_limit
):
    if max_x < 0.0 or max_y < 0.0:
        return None
    xs, ys = {0.0}, {0.0}
    for _, _, x1, y1 in boxes:
        if time.monotonic() >= deadline:
            return None
        cx = x1 + hx + 0.001
        cy = y1 + hy + 0.001
        if cx <= max_x:
            xs.add(cx)
        if cy <= max_y:
            ys.add(cy)
    if time.monotonic() >= deadline:
        return None
    xs, ys = sorted(xs), sorted(ys)
    for x in xs:
        for y in ys:
            if time.monotonic() >= deadline:
                return None
            if (x, y) in exhausted:
                continue
            for rot in rotations:
                if time.monotonic() >= deadline:
                    return None
                if index.can_place(rot, x, y):
                    return rot, x, y
            if len(exhausted) < cache_limit:
                exhausted.add((x, y))
    return None


def solve_blf(
    instance: ProblemInstance,
    time_limit_sec: float = 100.0,
    *,
    ordering: str = "area",
    angle_step: int = 30,
) -> List[Placement]:
    """MVP v1 baseline: Bottom-Left Fill with discrete rotations and ordering heuristics."""
    return _solve(instance, time_limit_sec, ordering=ordering, angle_step=angle_step)


def solve(instance: ProblemInstance, time_limit_sec: float = 100.0) -> List[Placement]:
    """Main competition solver entrypoint (MVP v2: AI-guided Interleaved NFP + SA)."""
    from .solver_v2 import solve_v2

    return solve_v2(instance, time_limit_sec=time_limit_sec)


def solve_v2(
    instance: ProblemInstance,
    time_limit_sec: float = 100.0,
    *,
    seed: int = 42,
    max_angles_per_piece: int = 2,
    enable_interleaving: bool = True,
) -> List[Placement]:
    """MVP v2 solver: AI geometric scoring + Interleaved Multi-Set NFP + Simulated Annealing."""
    from .solver_v2 import solve_v2 as _solve_v2

    return _solve_v2(
        instance,
        time_limit_sec=time_limit_sec,
        seed=seed,
        max_angles_per_piece=max_angles_per_piece,
        enable_interleaving=enable_interleaving,
    )


def _solve(
    instance: ProblemInstance,
    time_limit_sec: float,
    *,
    ordering: str,
    angle_step: int,
) -> List[Placement]:
    start = time.monotonic()
    clamped_limit = min(max(0.0, time_limit_sec), 120.0)
    safety_margin = min(0.25, clamped_limit * 0.2)
    deadline = start + max(0.0, clamped_limit - safety_margin)
    measures = {"area": piece_area, "perimeter": piece_perimeter, "concavity": piece_concavity_ratio}
    if ordering not in measures or angle_step not in (15, 30):
        raise ValueError("Unsupported ordering or angle step")
    if time.monotonic() >= deadline:
        return []

    ranked = []
    for spec in instance.pieces:
        if time.monotonic() >= deadline:
            return []
        ranked.append((measures[ordering](spec), spec))
    ranked.sort(key=lambda item: -item[0])
    prepared = []
    for _, spec in ranked:
        angles = (0,) if spec.is_circle else range(0, 360, angle_step)
        rotations = []
        for angle in angles:
            if time.monotonic() >= deadline:
                return []
            rotations.append(prepare_rotated_piece(spec, angle))
        hx = max(-rot.buf_bbox_at_origin[0] for rot in rotations)
        hy = max(-rot.buf_bbox_at_origin[1] for rot in rotations)
        max_x = instance.length - min(rot.width for rot in rotations)
        max_y = instance.width - min(rot.height for rot in rotations)
        prepared.append((spec.quantity, rotations, hx, hy, max_x, max_y))
    if not any(quantity > 0 for quantity, *_ in prepared):
        return []

    index = SheetCollisionIndex(instance.length, instance.width)
    # Placements only grow during search; pop occurs immediately before return.
    exhausted_by_spec = [set() for _ in prepared]
    cache_limit = _MAX_CACHE_POSITIONS // len(prepared)
    output: List[Placement] = []
    boxes = []
    set_id = 1
    while True:
        mark = len(output)
        for (quantity, rotations, hx, hy, max_x, max_y), exhausted in zip(
            prepared, exhausted_by_spec
        ):
            for _ in range(quantity):
                position = _find_position(
                    index, boxes, rotations, hx, hy, max_x, max_y, deadline, exhausted, cache_limit
                )
                if position is None:
                    break
                rot, x, y = position
                index.insert(rot, x, y)
                output.append(build_placement(set_id, rot, x, y))
                x0, y0, x1, y1 = rot.buf_bbox_at_origin
                boxes.append((x0 + x, y0 + y, x1 + x, y1 + y))
            else:
                continue
            break
        else:
            set_id += 1
            continue
        while len(output) > mark:
            index.pop()
            output.pop()
            boxes.pop()
        return output
