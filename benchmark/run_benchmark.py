"""Benchmark runner for evaluating and comparing solver versions across dataset files."""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from src.checker import CheckResult, check_solution, set_total_area
from src.io_parser import Placement, ProblemInstance, dump_placements, load_instance
from src.solver import solve, solve_blf, solve_v2
from src.visualizer import render_svg

OFFICIAL_TIME_LIMIT_SEC = 120.0

SolverFn = Callable[[ProblemInstance, float], List[Placement]]

SOLVER_REGISTRY: Dict[str, SolverFn] = {
    "v1": solve_blf,
    "v2": solve_v2,
}

CSV_COLUMNS = [
    "file",
    "solver",
    "status",
    "valid",
    "timed_out",
    "num_types",
    "pieces_per_set",
    "vertices_per_set",
    "set_area_mm2",
    "n_max",
    "n",
    "gap_to_n_max",
    "n_efficiency",
    "WA_mm2",
    "utilization",
    "elapsed_sec",
    "errors_count",
    "error_detail",
]


@dataclass(frozen=True)
class BenchmarkEntry:
    """Official-rule evaluation record for a single benchmark instance."""

    status: str  # "OK", "INVALID", "TIMEOUT", or "ERROR"
    valid: bool
    timed_out: bool
    num_sets: int
    waste_area: float
    utilization: float
    elapsed_sec: float
    errors_count: int
    file_name: str = ""
    solver_name: str = "v2"
    num_types: int = 0
    pieces_per_set: int = 0
    vertices_per_set: int = 0
    set_area_mm2: float = 0.0
    n_max: int = 0
    gap_to_n_max: int = 0
    n_efficiency: float = 0.0
    error_detail: str = ""


@dataclass(frozen=True)
class BenchmarkSummary:
    """Aggregate metrics over a list of `BenchmarkEntry` rows for one solver."""

    solver_name: str
    total_files: int
    ok_count: int
    invalid_count: int
    timeout_count: int
    error_count: int
    valid_rate: float
    total_sets: int
    mean_sets: float
    median_sets: float
    total_wa: float
    mean_wa: float
    mean_utilization: float
    median_utilization: float
    max_utilization: float
    total_time_sec: float
    mean_time_sec: float
    p95_time_sec: float
    max_time_sec: float


def resolve_solvers(mode: str) -> List[Tuple[str, SolverFn]]:
    """Resolve CLI `--solver` mode (`v1`, `v2`, `both`) into `(name, fn)` pairs."""
    if mode == "both":
        return [("v1", SOLVER_REGISTRY["v1"]), ("v2", SOLVER_REGISTRY["v2"])]
    if mode in SOLVER_REGISTRY:
        return [(mode, SOLVER_REGISTRY[mode])]
    raise ValueError(f"Unsupported solver mode '{mode}'. Expected 'v1', 'v2', or 'both'.")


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


def _instance_stats(instance: ProblemInstance) -> Tuple[int, int, int, float, int]:
    num_types = len(instance.pieces)
    pieces_per_set = sum(p.quantity for p in instance.pieces)
    vertices_per_set = sum(
        p.quantity * (len(p.vertices) if p.vertices is not None else 0)
        for p in instance.pieces
    )
    a_set = set_total_area(instance)
    sheet_area = float(instance.length * instance.width)
    n_max = math.floor(sheet_area / a_set) if a_set > 0.0 else 0
    return num_types, pieces_per_set, vertices_per_set, a_set, n_max


def evaluate_instance(
    instance: ProblemInstance,
    solver_fn: SolverFn = solve,
    time_limit_sec: float = OFFICIAL_TIME_LIMIT_SEC,
    *,
    file_name: str = "",
    solver_name: str = "v2",
    save_dir: Optional[Path] = None,
) -> BenchmarkEntry:
    """Run `solver_fn` and apply official scoring rules.

    Per official rules: any invalid solution, runtime error, or run exceeding
    `time_limit_sec` (120 s) receives penalty `WA = L * W` (`num_sets = 0`, `utilization = 0.0`).
    """
    sheet_area = float(instance.length * instance.width)
    num_types, pieces_per_set, vertices_per_set, a_set, n_max = _instance_stats(instance)

    t0 = time.perf_counter()
    try:
        placements = solver_fn(instance, time_limit_sec)
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        return BenchmarkEntry(
            status="ERROR",
            valid=False,
            timed_out=False,
            num_sets=0,
            waste_area=sheet_area,
            utilization=0.0,
            elapsed_sec=elapsed,
            errors_count=1,
            file_name=file_name,
            solver_name=solver_name,
            num_types=num_types,
            pieces_per_set=pieces_per_set,
            vertices_per_set=vertices_per_set,
            set_area_mm2=a_set,
            n_max=n_max,
            gap_to_n_max=n_max,
            n_efficiency=0.0,
            error_detail=f"{type(exc).__name__}: {exc}",
        )
    elapsed = time.perf_counter() - t0

    timed_out = elapsed > time_limit_sec
    raw_result = check_solution(instance, placements)

    if timed_out:
        status = "TIMEOUT"
        eff_valid = False
        eff_n = 0
        eff_wa = sheet_area
        eff_util = 0.0
        err_count = len(raw_result.errors) + 1
        err_detail = f"Timeout ({elapsed:.3f}s > {time_limit_sec:.3f}s)"
        render_result = CheckResult(
            valid=False,
            num_sets=0,
            waste_area=sheet_area,
            utilization=0.0,
            errors=[err_detail] + list(raw_result.errors),
            gap_pairs=raw_result.gap_pairs,
        )
    elif not raw_result.valid:
        status = "INVALID"
        eff_valid = False
        eff_n = 0
        eff_wa = sheet_area
        eff_util = 0.0
        err_count = len(raw_result.errors)
        err_detail = "; ".join(raw_result.errors[:2])
        render_result = CheckResult(
            valid=False,
            num_sets=0,
            waste_area=sheet_area,
            utilization=0.0,
            errors=list(raw_result.errors),
            gap_pairs=raw_result.gap_pairs,
        )
    else:
        status = "OK"
        eff_valid = True
        eff_n = raw_result.num_sets
        eff_wa = raw_result.waste_area
        eff_util = raw_result.utilization
        err_count = 0
        err_detail = ""
        render_result = raw_result

    if save_dir is not None and file_name:
        save_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(file_name).stem
        dump_placements(placements, save_dir / f"{stem}_{solver_name}.json")
        try:
            svg_text = render_svg(instance, placements, result=render_result)
            (save_dir / f"{stem}_{solver_name}.svg").write_text(svg_text, encoding="utf-8")
        except ValueError:
            # Skip SVG rendering if geometry is unrenderable (e.g. NaN or unknown piece_id);
            # the JSON artifact and INVALID/ERROR benchmark entry are still preserved.
            pass

    return BenchmarkEntry(
        status=status,
        valid=eff_valid,
        timed_out=timed_out,
        num_sets=eff_n,
        waste_area=eff_wa,
        utilization=eff_util,
        elapsed_sec=elapsed,
        errors_count=err_count,
        file_name=file_name,
        solver_name=solver_name,
        num_types=num_types,
        pieces_per_set=pieces_per_set,
        vertices_per_set=vertices_per_set,
        set_area_mm2=a_set,
        n_max=n_max,
        gap_to_n_max=max(0, n_max - eff_n),
        n_efficiency=(eff_n / n_max) if n_max > 0 else 0.0,
        error_detail=err_detail,
    )


def summarize_entries(entries: Sequence[BenchmarkEntry], solver_name: str) -> BenchmarkSummary:
    """Compute aggregate statistics (valid rate, n, WA, utilization, runtime) for a solver."""
    total = len(entries)
    if total == 0:
        return BenchmarkSummary(
            solver_name=solver_name,
            total_files=0,
            ok_count=0,
            invalid_count=0,
            timeout_count=0,
            error_count=0,
            valid_rate=0.0,
            total_sets=0,
            mean_sets=0.0,
            median_sets=0.0,
            total_wa=0.0,
            mean_wa=0.0,
            mean_utilization=0.0,
            median_utilization=0.0,
            max_utilization=0.0,
            total_time_sec=0.0,
            mean_time_sec=0.0,
            p95_time_sec=0.0,
            max_time_sec=0.0,
        )

    ok_count = sum(1 for e in entries if e.status == "OK")
    invalid_count = sum(1 for e in entries if e.status == "INVALID")
    timeout_count = sum(1 for e in entries if e.status == "TIMEOUT")
    error_count = sum(1 for e in entries if e.status == "ERROR")

    sets_list = [e.num_sets for e in entries]
    was = [e.waste_area for e in entries]
    utils = [e.utilization for e in entries]
    times = sorted(e.elapsed_sec for e in entries)
    p95_idx = min(total - 1, math.ceil(0.95 * total) - 1)

    return BenchmarkSummary(
        solver_name=solver_name,
        total_files=total,
        ok_count=ok_count,
        invalid_count=invalid_count,
        timeout_count=timeout_count,
        error_count=error_count,
        valid_rate=ok_count / total,
        total_sets=sum(sets_list),
        mean_sets=statistics.mean(sets_list),
        median_sets=statistics.median(sets_list),
        total_wa=sum(was),
        mean_wa=statistics.mean(was),
        mean_utilization=statistics.mean(utils),
        median_utilization=statistics.median(utils),
        max_utilization=max(utils),
        total_time_sec=sum(times),
        mean_time_sec=statistics.mean(times),
        p95_time_sec=times[p95_idx],
        max_time_sec=times[-1],
    )


def write_csv(entries: Sequence[BenchmarkEntry], out_csv: Path) -> None:
    """Write benchmark rows to `out_csv` using standard `CSV_COLUMNS`."""
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for e in entries:
            writer.writerow(
                {
                    "file": e.file_name,
                    "solver": e.solver_name,
                    "status": e.status,
                    "valid": e.valid,
                    "timed_out": e.timed_out,
                    "num_types": e.num_types,
                    "pieces_per_set": e.pieces_per_set,
                    "vertices_per_set": e.vertices_per_set,
                    "set_area_mm2": f"{e.set_area_mm2:.2f}",
                    "n_max": e.n_max,
                    "n": e.num_sets,
                    "gap_to_n_max": e.gap_to_n_max,
                    "n_efficiency": f"{e.n_efficiency:.6f}",
                    "WA_mm2": f"{e.waste_area:.2f}",
                    "utilization": f"{e.utilization:.6f}",
                    "elapsed_sec": f"{e.elapsed_sec:.4f}",
                    "errors_count": e.errors_count,
                    "error_detail": e.error_detail,
                }
            )


def run(
    dataset_dir: Path,
    limit: Optional[int] = 10,
    time_limit_sec: float = OFFICIAL_TIME_LIMIT_SEC,
    *,
    manifest: Optional[Path] = None,
    solver_mode: str = "v2",
    out_csv: Optional[Path] = None,
    save_dir: Optional[Path] = None,
) -> List[BenchmarkEntry]:
    files = resolve_json_files(dataset_dir, limit=limit, manifest=manifest)
    if not files:
        print(f"No JSON files found in {dataset_dir} (or {dataset_dir / 'train'})")
        return []

    solvers = resolve_solvers(solver_mode)
    all_entries: List[BenchmarkEntry] = []
    by_solver: Dict[str, List[BenchmarkEntry]] = {name: [] for name, _ in solvers}

    for fpath in files:
        instance = load_instance(fpath)
        for solver_name, solver_fn in solvers:
            entry = evaluate_instance(
                instance,
                solver_fn=solver_fn,
                time_limit_sec=time_limit_sec,
                file_name=fpath.name,
                solver_name=solver_name,
                save_dir=save_dir,
            )
            all_entries.append(entry)
            by_solver[solver_name].append(entry)
            print(
                f"[{solver_name}] {fpath.name}: status={entry.status}, "
                f"n={entry.num_sets}/{entry.n_max}, WA={entry.waste_area:.2f} mm^2, "
                f"util={entry.utilization:.2%}, time={entry.elapsed_sec:.3f}s",
                flush=True,
            )

    print("-" * 78)
    for solver_name, entries in by_solver.items():
        s = summarize_entries(entries, solver_name)
        print(
            f"Summary [{solver_name}] ({s.total_files} files): "
            f"valid={s.ok_count}/{s.total_files} ({s.valid_rate:.1%}), "
            f"mean_n={s.mean_sets:.2f} (sum={s.total_sets}), "
            f"mean_util={s.mean_utilization:.2%} (max={s.max_utilization:.2%}), "
            f"Total WA={s.total_wa:,.2f} mm^2, "
            f"time_avg={s.mean_time_sec:.3f}s / max={s.max_time_sec:.3f}s",
            flush=True,
        )

    if "v1" in by_solver and "v2" in by_solver:
        v1_list = by_solver["v1"]
        v2_list = by_solver["v2"]
        wins = sum(1 for a, b in zip(v1_list, v2_list) if b.waste_area < a.waste_area - 0.01)
        ties = sum(1 for a, b in zip(v1_list, v2_list) if abs(b.waste_area - a.waste_area) <= 0.01)
        losses = len(v1_list) - wins - ties
        s1 = summarize_entries(v1_list, "v1")
        s2 = summarize_entries(v2_list, "v2")
        wa_saved = s1.total_wa - s2.total_wa
        print(
            f"Head-to-Head (v2 vs v1): wins={wins}, ties={ties}, losses={losses} | "
            f"delta_sets={s2.total_sets - s1.total_sets:+d} ({s1.mean_sets:.2f} -> {s2.mean_sets:.2f}) | "
            f"delta_util={(s2.mean_utilization - s1.mean_utilization) * 100:+.2f}pp | "
            f"WA_saved={wa_saved:,.2f} mm^2",
            flush=True,
        )

    if out_csv is not None:
        write_csv(all_entries, out_csv)
        print(f"Saved CSV report to {out_csv}", flush=True)

    return all_entries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run nesting benchmark.")
    parser.add_argument(
        "dataset_dir",
        type=Path,
        help="Path to JSON dataset folder (e.g. data/ITHackathon or data/ITHackathon/train)",
    )
    parser.add_argument(
        "--solver",
        choices=("v1", "v2", "both"),
        default="v2",
        help="Solver version to evaluate: v1 (BLF), v2 (AI+NFP+SA), or both (default: v2)",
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
    parser.add_argument("--out-csv", type=Path, help="Path to write detailed CSV results")
    parser.add_argument(
        "--save-dir",
        type=Path,
        help="Optional directory to save per-instance solution JSON and rendered SVG files",
    )
    args = parser.parse_args()
    file_limit = 10 if args.limit is None and args.manifest is None else args.limit
    run(
        args.dataset_dir,
        limit=file_limit,
        time_limit_sec=args.time_limit,
        manifest=args.manifest,
        solver_mode=args.solver,
        out_csv=args.out_csv,
        save_dir=args.save_dir,
    )
