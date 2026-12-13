"""Main solver interface for 2D irregular nesting."""

from __future__ import annotations

from typing import List

from .io_parser import Placement, ProblemInstance


def solve(instance: ProblemInstance, time_limit_sec: float = 100.0) -> List[Placement]:
    """Solve a nesting instance within the given time budget.

    Currently returns an empty valid placement list as a baseline skeleton.
    """
    _ = instance
    _ = time_limit_sec
    return []
