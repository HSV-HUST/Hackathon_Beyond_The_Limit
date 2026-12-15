"""Benchmark runner for evaluating solver performance across dataset files."""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from src.checker import check_solution
from src.io_parser import Placement, ProblemInstance, load_instance
from src.solver import solve

OFFICIAL_TIME_LIMIT_SEC = 120.0


@dataclass(frozen=True)
class BenchmarkEntry:
    """Official-rule evaluation record for a single benchmark instance."""

    status: str  # "OK", "INVALID", or "TIMEOUT"
    valid: bool
    timed_out: bool
    num_sets: int
    waste_area: float
    utilization: float
    elapsed_sec: float
    errors_count: int


def resolve_json_files(
    dataset_dir: Path, limit: Optional[int] = None, *, manifest: Optional[Path] = None
) -> List[Path]:
    """Locate JSON files in the dataset root or train directory, in manifest order if given."""
    files = sorted(dataset_dir.glob("*.json"))
    if not files:
        train_dir = dataset_dir / "train"
        if train_dir.is_dir():
            files = sorted(train_dir.glob("*.json"))
    if manifest is not None:
        names = manifest.read_text(encoding="utf-8").split()
        if not names or len(names) != len(set(names)):
            raise ValueError(f"{manifest}: expected a nonempty list of unique filenames")
        by_name = {path.name: path for path in files}
        missing = [name for name in names if name not in by_name]
        if missing:
            raise ValueError(
                f"{manifest}: {len(missing)} files not found in {dataset_dir} "
                f"(first: {missing[0]})"
            )
        files = [by_name[name] for name in names]
    if limit is not None and limit > 0:
        files = files[:limit]
    return files


def evaluate_instance(
    instance: ProblemInstance,
    solver_fn: Callable[[ProblemInstance, float], List[Placement]] = solve,
    time_limit_sec: float = OFFICIAL_TIME_LIMIT_SEC,
) -> BenchmarkEntry:
    """Run `solver_fn` and apply official scoring rules.

    Per official rules: any invalid solution or run exceeding `time_limit_sec` (120 s)
    receives penalty `WA = L * W` (`num_sets = 0`, `utilization = 0.0`).
    """
    sheet_area = float(instance.length * instance.width)
    t0 = time.perf_counter()
    placements = solver_fn(instance, time_limit_sec)
    elapsed = time.perf_counter() - t0

    timed_out = elapsed > time_limit_sec
    result = check_solution(instance, placements)

    if timed_out:
        return BenchmarkEntry(
            status="TIMEOUT",
            valid=False,
            timed_out=True,
            num_sets=0,
            waste_area=sheet_area,
            utilization=0.0,
            elapsed_sec=elapsed,
            errors_count=len(result.errors),
        )

    if not result.valid:
        return BenchmarkEntry(
            status="INVALID",
            valid=False,
            timed_out=False,
            num_sets=0,
            waste_area=sheet_area,
            utilization=0.0,
            elapsed_sec=elapsed,
            errors_count=len(result.errors),
        )

    return BenchmarkEntry(
        status="OK",
        valid=True,
        timed_out=False,
        num_sets=result.num_sets,
        waste_area=result.waste_area,
        utilization=result.utilization,
        elapsed_sec=elapsed,
        errors_count=0,
    )


def run(
    dataset_dir: Path,
    limit: Optional[int] = 10,
    time_limit_sec: float = OFFICIAL_TIME_LIMIT_SEC,
    *,
    manifest: Optional[Path] = None,
) -> None:
    files = resolve_json_files(dataset_dir, limit=limit, manifest=manifest)
    if not files:
        print(f"No JSON files found in {dataset_dir} (or {dataset_dir / 'train'})")
        return

    total_wa = 0.0
    total_time = 0.0
    ok_count = 0
    for fpath in files:
        instance = load_instance(fpath)
        entry = evaluate_instance(instance, time_limit_sec=time_limit_sec)
        total_wa += entry.waste_area
        total_time += entry.elapsed_sec
        if entry.status == "OK":
            ok_count += 1
        print(
            f"{fpath.name}: status={entry.status}, n={entry.num_sets}, "
            f"WA={entry.waste_area:.2f} mm^2, util={entry.utilization:.2%}, "
            f"time={entry.elapsed_sec:.3f}s"
        )

    print(
        f"Summary ({len(files)} files): ok={ok_count}/{len(files)}, "
        f"Total WA={total_wa:.2f} mm^2, Total time={total_time:.3f}s"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run nesting benchmark.")
    parser.add_argument(
        "dataset_dir",
        type=Path,
        help="Path to JSON dataset folder (e.g. data/ITHackathon or data/ITHackathon/train)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Max files to evaluate (default: 10 without a manifest; pass 0 for all)",
    )
    parser.add_argument("--manifest", type=Path, help="Ordered list of dataset filenames")
    parser.add_argument(
        "--time-limit",
        type=float,
        default=OFFICIAL_TIME_LIMIT_SEC,
        help="Per-instance time limit in seconds (official: 120.0)",
    )
    args = parser.parse_args()
    file_limit = 10 if args.limit is None and args.manifest is None else args.limit
    run(
        args.dataset_dir, limit=file_limit, time_limit_sec=args.time_limit, manifest=args.manifest
    )
