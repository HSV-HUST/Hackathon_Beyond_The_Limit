"""JSON input/output parser and formatter for IT Hackathon 2026."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

Point = Tuple[float, float]


@dataclass(frozen=True)
class PieceSpec:
    """Specification of a single piece type in a set."""

    piece_id: str
    quantity: int
    vertices: Optional[List[Point]] = None
    radius: Optional[int] = None

    @property
    def is_circle(self) -> bool:
        return self.radius is not None


@dataclass(frozen=True)
class ProblemInstance:
    """Parsed problem instance from an input JSON file."""

    length: int
    width: int
    pieces: List[PieceSpec]


@dataclass(frozen=True)
class Placement:
    """Single placed piece in the output solution."""

    set_id: int
    piece_id: str
    vertices: Optional[List[Point]] = None
    center: Optional[Point] = None


def load_instance(path: str | Path) -> ProblemInstance:
    """Load a nesting problem instance from a JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    pieces: List[PieceSpec] = []
    for item in data["pieces"]:
        verts = (
            [(float(x), float(y)) for x, y in item["vertices"]]
            if "vertices" in item
            else None
        )
        radius = int(item["radius"]) if "radius" in item else None
        pieces.append(
            PieceSpec(
                piece_id=str(item["id"]),
                quantity=int(item["quantity"]),
                vertices=verts,
                radius=radius,
            )
        )
    return ProblemInstance(
        length=int(data["L"]),
        width=int(data["W"]),
        pieces=pieces,
    )


def _round_coord(value: float, precision: int = 9) -> float:
    """Round coordinate to at least 9 decimal places as recommended by the spec."""
    return round(float(value), precision)


def dump_placements(
    placements: List[Placement],
    path: str | Path,
    precision: int = 9,
) -> None:
    """Serialize placements to the official JSON output format."""
    serialized = []
    for p in placements:
        entry: dict = {
            "set_id": int(p.set_id),
            "piece_id": p.piece_id,
        }
        if p.center is not None:
            entry["center"] = [
                _round_coord(p.center[0], precision),
                _round_coord(p.center[1], precision),
            ]
        elif p.vertices is not None:
            entry["vertices"] = [
                [_round_coord(x, precision), _round_coord(y, precision)]
                for x, y in p.vertices
            ]
        else:
            raise ValueError(
                f"Placement for piece '{p.piece_id}' (set {p.set_id}) has neither vertices nor center."
            )
        serialized.append(entry)

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps({"placements": serialized}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
