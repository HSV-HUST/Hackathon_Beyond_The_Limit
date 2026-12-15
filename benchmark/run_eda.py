"""Analyze the official inputs and generate reproducible benchmark manifests."""

from __future__ import annotations

import argparse
import csv
import math
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean, median

from benchmark.run_benchmark import resolve_json_files
from src.checker import set_total_area
from src.geometry_utils import piece_concavity_ratio
from src.io_parser import load_instance

CONCAVITY_TOLERANCE = 1e-9
OFFICIAL_FILENAMES = {f"set_{index:06d}.json" for index in range(1000)}


@dataclass(frozen=True)
class InstanceMetrics:
    filename: str
    length_mm: int
    width_mm: int
    piece_types: int
    pieces_per_set: int
    polygon_types: int
    polygon_pieces: int
    concave_types: int
    concave_pieces: int
    vertex_count_per_set: int
    max_vertices: int
    set_area_mm2: float
    n_max: int

    @property
    def concave_type_share(self) -> float:
        return self.concave_types / self.polygon_types if self.polygon_types else 0.0

    @property
    def concave_piece_share(self) -> float:
        return self.concave_pieces / self.polygon_pieces if self.polygon_pieces else 0.0


def analyze_file(path: Path, vertex_counts: Counter[int]) -> InstanceMetrics:
    instance = load_instance(path)
    polygons = [piece for piece in instance.pieces if piece.vertices and not piece.is_circle]
    concave = [
        piece for piece in polygons if piece_concavity_ratio(piece) > CONCAVITY_TOLERANCE
    ]
    vertices = [len(piece.vertices) for piece in polygons]
    vertex_counts.update(vertices)
    area = set_total_area(instance)
    if not math.isfinite(area) or area <= 0:
        raise ValueError(f"{path}: invalid set area {area}")
    return InstanceMetrics(
        filename=path.name,
        length_mm=instance.length,
        width_mm=instance.width,
        piece_types=len(instance.pieces),
        pieces_per_set=sum(piece.quantity for piece in instance.pieces),
        polygon_types=len(polygons),
        polygon_pieces=sum(piece.quantity for piece in polygons),
        concave_types=len(concave),
        concave_pieces=sum(piece.quantity for piece in concave),
        vertex_count_per_set=sum(
            count * piece.quantity for count, piece in zip(vertices, polygons)
        ),
        max_vertices=max(vertices, default=0),
        set_area_mm2=area,
        n_max=math.floor(instance.length * instance.width / area),
    )


def make_splits(rows: list[InstanceMetrics]) -> dict[str, list[InstanceMetrics]]:
    # Average occupied ranks give ties identical scores for each feature.
    features = ("pieces_per_set", "vertex_count_per_set", "concave_piece_share")
    ranks = {}
    for feature in features:
        counts = Counter(getattr(row, feature) for row in rows)
        rank_by_value = {}
        position = 0
        for value, count in sorted(counts.items()):
            rank_by_value[value] = 2 * position + count - 1
            position += count
        ranks[feature] = rank_by_value

    def complexity(row: InstanceMetrics) -> tuple[int, str]:
        score = sum(ranks[feature][getattr(row, feature)] for feature in features)
        return score, row.filename

    ranked = sorted(rows, key=complexity)
    dev, val = [], []
    for band_index in range(5):
        start = band_index * len(ranked) // 5
        stop = (band_index + 1) * len(ranked) // 5
        band = ranked[start:stop]
        # Cover the center and both sides of each band, including the global extremes.
        dev_indices = {
            0 if band_index == 0 else len(band) // 10,
            len(band) // 2,
            len(band) - 1 if band_index == 4 else 9 * len(band) // 10,
        }
        dev.extend(band[index] for index in sorted(dev_indices))
        remaining = [row for index, row in enumerate(band) if index not in dev_indices]
        val.extend(remaining[(2 * index + 1) * len(remaining) // 40] for index in range(20))
    return {"dev": dev, "val": val, "full": sorted(rows, key=lambda row: row.filename)}


def write_csv(path: Path, rows: list[InstanceMetrics]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        shares = ["concave_type_share", "concave_piece_share"]
        writer = csv.DictWriter(stream, fieldnames=[*asdict(rows[0]), *shares])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                **asdict(row),
                **{field: getattr(row, field) for field in shares},
            })


def print_summary(splits: dict[str, list[InstanceMetrics]], vertices: Counter[int]) -> None:
    rows = splits["full"]
    print(f"Files: {len(rows)}")
    print(f"Sheet dimensions: {Counter((row.length_mm, row.width_mm) for row in rows)}")
    print("Metric | Min | Median | Mean | Max")
    for field in (
        "piece_types", "pieces_per_set", "max_vertices", "vertex_count_per_set",
        "concave_type_share", "concave_piece_share", "set_area_mm2", "n_max",
    ):
        values = [getattr(row, field) for row in rows]
        print(f"{field} | {min(values):.6f} | {median(values):.6f} | "
              f"{mean(values):.6f} | {max(values):.6f}")
    values = sorted(vertices.elements())
    print(f"Vertices per polygon type: {values[0]} / {median(values):g} / "
          f"{mean(values):.2f} / {values[-1]}")
    for first, last in ((3, 8), (9, 16), (17, 32), (33, 64), (65, max(65, values[-1]))):
        print(f"{first}–{last} vertices: {sum(vertices[n] for n in range(first, last + 1))}")
    for field, total in (("concave_types", "polygon_types"), ("concave_pieces", "polygon_pieces")):
        count = sum(getattr(row, field) for row in rows)
        denominator = sum(getattr(row, total) for row in rows)
        print(f"{field}: {count}/{denominator} ({count / denominator:.2%})")
    print(f"Circle types: {sum(row.piece_types - row.polygon_types for row in rows)}")
    print(f"Files with concave polygons: {sum(row.concave_types > 0 for row in rows)}")
    print(f"Files with n_max >= 30: {sum(row.n_max >= 30 for row in rows)}")
    print("Split | Files | Pieces/set | Vertices/set | n_max")
    for name, subset in splits.items():
        pieces = [row.pieces_per_set for row in subset]
        vertex_totals = [row.vertex_count_per_set for row in subset]
        bounds = [row.n_max for row in subset]
        print(f"{name} | {len(subset)} | {min(pieces)}–{max(pieces)} | "
              f"{min(vertex_totals)}–{max(vertex_totals)} | {min(bounds)}–{max(bounds)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_dir", type=Path, help="Dataset root or its train directory")
    parser.add_argument("--split-dir", type=Path, default=Path("benchmark/splits"))
    parser.add_argument("--csv", type=Path, default=Path("outputs/eda/instances.csv"))
    args = parser.parse_args()

    paths = resolve_json_files(args.dataset_dir)
    names = {path.name for path in paths}
    if names != OFFICIAL_FILENAMES:
        parser.error(f"Expected the 1,000 official files in {args.dataset_dir} "
                     f"({len(OFFICIAL_FILENAMES - names)} missing, "
                     f"{len(names - OFFICIAL_FILENAMES)} unexpected).")

    vertices: Counter[int] = Counter()
    rows = [analyze_file(path, vertices) for path in paths]
    splits = make_splits(rows)
    write_csv(args.csv, rows)
    args.split_dir.mkdir(parents=True, exist_ok=True)
    for name, subset in splits.items():
        manifest = args.split_dir / f"{name}.txt"
        manifest.write_text("".join(f"{row.filename}\n" for row in subset), encoding="utf-8")
    print_summary(splits, vertices)


if __name__ == "__main__":
    main()
