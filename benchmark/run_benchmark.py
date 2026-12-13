"""Benchmark runner for evaluating solver performance across dataset files."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from src.checker import evaluate_empty_or_basic
from src.io_parser import load_instance
from src.solver import solve


def run(dataset_dir: Path, limit: int = 10) -> None:
    files = sorted(dataset_dir.glob("*.json"))[:limit]
    if not files:
        print(f"No JSON files found in {dataset_dir}")
        return

    total_wa = 0.0
    for fpath in files:
        instance = load_instance(fpath)
        t0 = time.perf_counter()
        placements = solve(instance, time_limit_sec=100.0)
        elapsed = time.perf_counter() - t0
        result = evaluate_empty_or_basic(instance, placements)
        total_wa += result.waste_area
        print(
            f"{fpath.name}: valid={result.valid}, n={result.num_sets}, "
            f"WA={result.waste_area:.2f} mm^2, util={result.utilization:.2%}, "
            f"time={elapsed:.3f}s"
        )

    print(f"Total WA ({len(files)} files): {total_wa:.2f} mm^2")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run nesting benchmark.")
    parser.add_argument("dataset_dir", type=Path, help="Path to JSON dataset folder")
    parser.add_argument("--limit", type=int, default=10, help="Max files to evaluate")
    args = parser.parse_args()
    run(args.dataset_dir, args.limit)
