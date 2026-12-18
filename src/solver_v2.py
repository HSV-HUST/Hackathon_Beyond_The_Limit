"""MVP v2 solver: AI-guided Interleaved Multi-Set NFP + Anytime Simulated Annealing.

Progressive Anytime Architecture:
1. Stage 1 (Fast 1-angle NFP Seed): Uses `ai_scorer` to pick the best principal-axis
   orientation per piece and packs complete sets one-by-one with immediate commit,
   warming `NfpCache` 4x faster than multi-angle cold starts.
2. Stage 2 (Interleaved Multi-Set + 0/180 Interlocking + Simulated Annealing):
   Once a strong valid baseline is banked and time remains, introduces 180-deg head-to-toe
   interlocking on the largest pieces and runs Anytime Simulated Annealing over a continuous
   strip-length surrogate objective `max_x + 1e-4 * mean_x`, interleaving `batch_sets = 2`
   complete sets atomically with 1-set tail fill.
3. Safety Fallback: If a very tight time budget expires on an ultra-high-vertex file before
   NFP completes its first set, falls back to `solve_blf` within the remaining time budget
   so `solve_v2` always returns a valid solution within `time_limit_sec`.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .ai_scorer import rank_pieces_for_placement, select_candidate_angles
from .checker import set_total_area
from .geometry_utils import RotatedPiece, build_placement
from .io_parser import PieceSpec, Placement, ProblemInstance
from .nfp import NfpCache, NfpSheet

_OFFICIAL_MAX_TIME_SEC = 120.0


@dataclass(frozen=True)
class _SolverConfig:
    """Chromosome encoding piece ordering, rotation preferences, and interleaving mode."""

    order: Tuple[int, ...]
    angle_indices: Tuple[int, ...]
    alternate_angles: Tuple[bool, ...]
    rule: str  # "bottom_left" or "min_bound"
    batch_sets: int  # 1 or 2


def _pack_batch(
    sheet: NfpSheet,
    specs: Sequence[PieceSpec],
    rot_table: Sequence[Sequence[RotatedPiece]],
    config: _SolverConfig,
    start_set_id: int,
    batch_size: int,
    deadline: float,
) -> Optional[List[Placement]]:
    """Atomically pack `batch_size` interleaved complete sets; rollback on failure."""
    placed_count = 0
    batch_placements: List[Placement] = []

    for spec_idx in config.order:
        spec = specs[spec_idx]
        rots = rot_table[spec_idx]
        n_rots = len(rots)
        base_ang = config.angle_indices[spec_idx] % n_rots
        alt = config.alternate_angles[spec_idx] and n_rots > 1

        total_copies = spec.quantity * batch_size
        for copy_idx in range(total_copies):
            if time.perf_counter() >= deadline:
                for _ in range(placed_count):
                    sheet.pop()
                return None

            set_id = start_set_id + (copy_idx % batch_size)
            primary_idx = (base_ang + (copy_idx % 2)) % n_rots if alt else base_ang
            rot = rots[primary_idx]
            pos = sheet.find_best_position(rot, rule=config.rule, deadline=deadline)

            if pos is None and n_rots > 1 and alt and time.perf_counter() < deadline:
                fallback_idx = (primary_idx + 1) % n_rots
                rot = rots[fallback_idx]
                pos = sheet.find_best_position(rot, rule=config.rule, deadline=deadline)

            if pos is None:
                for _ in range(placed_count):
                    sheet.pop()
                return None

            sheet.insert(rot, pos[0], pos[1])
            placed_count += 1
            batch_placements.append(build_placement(set_id, rot, pos[0], pos[1]))

    return batch_placements


def _evaluate_strip_block(
    sheet: NfpSheet,
    specs: Sequence[PieceSpec],
    rot_table: Sequence[Sequence[RotatedPiece]],
    config: _SolverConfig,
    block_sets: int,
    deadline: float,
) -> Optional[Tuple[float, float, List[Placement]]]:
    """Pack a small `block_sets` strip on the warm cache to score compactness quickly."""
    sheet.clear()
    pls = _pack_batch(
        sheet,
        specs,
        rot_table,
        config,
        start_set_id=1,
        batch_size=block_sets,
        deadline=deadline,
    )
    if pls is None:
        return None
    max_x = sheet.current_max_x
    mean_x = sum(
        (p.center[0] if p.center is not None else min(v[0] for v in p.vertices))  # type: ignore[union-attr]
        for p in pls
    ) / max(1, len(pls))
    return (max_x, mean_x, pls)


def _pack_full_sheet(
    sheet: NfpSheet,
    specs: Sequence[PieceSpec],
    rot_table: Sequence[Sequence[RotatedPiece]],
    config: _SolverConfig,
    max_sets_bound: int,
    deadline: float,
    first_set_deadline: Optional[float] = None,
) -> Tuple[List[Placement], int, float, bool]:
    """Pack as many complete sets as possible across `[0, L] x [0, W]` using `config`.

    Returns `(placements, num_sets, max_x, exhausted_sheet)` where `exhausted_sheet` is True
    when packing stopped because no further set fit (rather than hitting `deadline`).
    """
    sheet.clear()
    placements: List[Placement] = []
    next_set_id = 1
    batch_size = max(1, config.batch_sets)
    exhausted_sheet = False

    while next_set_id <= max_sets_bound:
        step_deadline = (
            first_set_deadline
            if (next_set_id == 1 and first_set_deadline is not None)
            else deadline
        )
        if time.perf_counter() >= step_deadline:
            break

        remaining_sets = max_sets_bound - next_set_id + 1
        cur_batch = min(batch_size, remaining_sets)

        batch_pls = _pack_batch(
            sheet,
            specs,
            rot_table,
            config,
            start_set_id=next_set_id,
            batch_size=cur_batch,
            deadline=step_deadline,
        )
        if batch_pls is not None:
            placements.extend(batch_pls)
            next_set_id += cur_batch
            continue

        if time.perf_counter() >= step_deadline:
            break

        # If a multi-set interleaved batch failed near the right edge, fall back to 1-set tail fill.
        if cur_batch > 1:
            batch_size = 1
            continue
        exhausted_sheet = True
        break

    if next_set_id > max_sets_bound:
        exhausted_sheet = True
    num_sets = next_set_id - 1
    return placements, num_sets, sheet.current_max_x, exhausted_sheet


def _mutate_config(
    cfg: _SolverConfig,
    rot_counts: Sequence[int],
    allow_interleave: bool,
    rng: random.Random,
) -> _SolverConfig:
    """Generate a neighboring configuration for Simulated Annealing."""
    k = len(cfg.order)
    order = list(cfg.order)
    angle_indices = list(cfg.angle_indices)
    alternate = list(cfg.alternate_angles)
    rule = cfg.rule
    batch_sets = cfg.batch_sets

    move = rng.random()
    if move < 0.45:
        rotatable = [i for i in range(k) if rot_counts[i] > 1]
        if rotatable:
            idx = rng.choice(rotatable)
            if rng.random() < 0.5:
                angle_indices[idx] = (angle_indices[idx] + 1) % rot_counts[idx]
            else:
                alternate[idx] = not alternate[idx]
        elif k >= 2:
            a, b = rng.sample(range(k), 2)
            order[a], order[b] = order[b], order[a]
    elif move < 0.85 and k >= 2:
        a, b = rng.sample(range(k), 2)
        if rng.random() < 0.6:
            order[a], order[b] = order[b], order[a]
        else:
            item = order.pop(a)
            order.insert(b, item)
    else:
        if allow_interleave and rng.random() < 0.5:
            batch_sets = 1 if batch_sets == 2 else 2
        else:
            rule = "min_bound" if rule == "bottom_left" else "bottom_left"

    return _SolverConfig(
        order=tuple(order),
        angle_indices=tuple(angle_indices),
        alternate_angles=tuple(alternate),
        rule=rule,
        batch_sets=batch_sets,
    )


def solve_v2(
    instance: ProblemInstance,
    time_limit_sec: float = 100.0,
    *,
    seed: int = 42,
    max_angles_per_piece: int = 2,
    enable_interleaving: bool = True,
) -> List[Placement]:
    """MVP v2 anytime solver: AI geometric scoring + Interleaved NFP + Simulated Annealing."""
    start = time.perf_counter()
    clamped_limit = min(max(0.0, float(time_limit_sec)), _OFFICIAL_MAX_TIME_SEC)
    if not math.isfinite(clamped_limit) or clamped_limit <= 0.0:
        return []
    safety_margin = min(0.8, max(0.25, clamped_limit * 0.12))
    deadline = start + max(0.0, clamped_limit - safety_margin)

    active_specs = [sp for sp in instance.pieces if sp.quantity > 0]
    if not active_specs or time.perf_counter() >= deadline:
        return []

    a_set = set_total_area(instance)
    if a_set <= 0.0:
        return []
    n_max = math.floor((float(instance.length) * float(instance.width)) / a_set)
    if n_max <= 0:
        return []

    # 1. AI geometric feature ranking & Top-K rotation selection
    ranked_specs = [
        sp for sp in rank_pieces_for_placement(instance) if sp.quantity > 0
    ]
    k_types = len(ranked_specs)
    cache = NfpCache()
    sheet = NfpSheet(instance.length, instance.width, cache=cache)

    rot_table: List[List[RotatedPiece]] = []
    for spec in ranked_specs:
        if time.perf_counter() >= deadline:
            return []
        angles = select_candidate_angles(
            spec, instance.length, instance.width, max_angles=max_angles_per_piece
        )
        rots = [cache.get_rotated_piece(spec, ang) for ang in angles]
        rot_table.append(rots)
    rot_counts = [len(rots) for rots in rot_table]

    # 2. Stage 1 — Fast 1-angle NFP Seed (4x faster cold NFP cache, immediate per-set commit)
    # Only cap Set 1 with a BLF fallback reserve; once Set 1 succeeds, use the warm cache
    # across the full sheet until naturally full or deadline.
    blf_reserve = min(1.4, clamped_limit * 0.28) if clamped_limit >= 2.0 else 0.0
    first_set_deadline = max(start + 0.1, deadline - blf_reserve)

    seed_cfg = _SolverConfig(
        order=tuple(range(k_types)),
        angle_indices=tuple(0 for _ in range(k_types)),
        alternate_angles=tuple(False for _ in range(k_types)),
        rule="bottom_left",
        batch_sets=1,
    )
    best_placements, best_n, best_max_x, _ = _pack_full_sheet(
        sheet,
        ranked_specs,
        rot_table,
        seed_cfg,
        n_max,
        deadline,
        first_set_deadline=first_set_deadline,
    )

    # If Stage 1 couldn't finish Set 1 before first_set_deadline (e.g. 2500-vertex file at 3-5s),
    # fall back cleanly to fast BLF in the reserved time slice so we never return 0 unnecessarily.
    if best_n == 0 and time.perf_counter() < deadline:
        rem = deadline - time.perf_counter()
        if rem > 0.15:
            from .solver import solve_blf

            blf_pls = solve_blf(instance, time_limit_sec=rem)
            if blf_pls:
                return blf_pls
        return best_placements

    if best_n >= n_max or time.perf_counter() >= deadline:
        return best_placements

    # 3. Stage 2 — Interleaved Multi-Set (batch_sets = 2) + 0/180 Head-to-Toe Interlocking
    # Focus 180-deg alternation on the top 4 largest piece types first to keep NFP cache fast.
    allow_interleave = enable_interleaving and n_max >= 2
    interleave_cfg = _SolverConfig(
        order=tuple(range(k_types)),
        angle_indices=tuple(0 for _ in range(k_types)),
        alternate_angles=tuple(i < 4 and rot_counts[i] > 1 for i in range(k_types)),
        rule="bottom_left",
        batch_sets=2 if allow_interleave else 1,
    )
    evaluated_full = {seed_cfg}

    if time.perf_counter() < deadline:
        evaluated_full.add(interleave_cfg)
        cand_pls, cand_n, cand_max_x, _ = _pack_full_sheet(
            sheet, ranked_specs, rot_table, interleave_cfg, n_max, deadline
        )
        if cand_n > best_n or (cand_n == best_n and cand_max_x < best_max_x):
            best_placements, best_n, best_max_x = cand_pls, cand_n, cand_max_x

    if best_n >= n_max or time.perf_counter() >= deadline:
        return best_placements

    # 4. Stage 3 — Anytime Simulated Annealing over warm NfpCache
    # Optimize a compact strip block (1 or 2 interleaved sets), expanding strictly better
    # strip configs to the full sheet while budget permits.
    rng = random.Random(seed)
    block_sets = 2 if (allow_interleave and best_n >= 2) else 1
    current_cfg = interleave_cfg if allow_interleave else seed_cfg
    current_block = _evaluate_strip_block(
        sheet, ranked_specs, rot_table, current_cfg, block_sets, deadline
    )
    if current_block is None:
        return best_placements

    current_energy = current_block[0] + 1e-4 * current_block[1]
    best_block_energy = current_energy
    best_block_cfg = current_cfg
    temperature = max(15.0, 0.05 * current_block[0])
    rem_sa = deadline - time.perf_counter()
    sa_end = deadline - min(3.0, max(0.5, rem_sa * 0.25))
    full_eval_budget = 6

    while time.perf_counter() < sa_end and best_n < n_max:
        neighbor = _mutate_config(current_cfg, rot_counts, allow_interleave, rng)
        cand_block = _evaluate_strip_block(
            sheet, ranked_specs, rot_table, neighbor, block_sets, sa_end
        )
        if cand_block is None:
            break
        cand_energy = cand_block[0] + 1e-4 * cand_block[1]
        delta = cand_energy - current_energy

        if delta < 0.0 or (
            temperature > 1e-3 and rng.random() < math.exp(-delta / temperature)
        ):
            current_cfg = neighbor
            current_energy = cand_energy

        if cand_energy < best_block_energy - 0.25:
            best_block_energy = cand_energy
            best_block_cfg = neighbor
            if (
                full_eval_budget > 0
                and neighbor not in evaluated_full
                and time.perf_counter() < deadline
            ):
                evaluated_full.add(neighbor)
                full_eval_budget -= 1
                cand_pls, cand_n, cand_max_x, _ = _pack_full_sheet(
                    sheet, ranked_specs, rot_table, neighbor, n_max, deadline
                )
                if cand_n > best_n or (cand_n == best_n and cand_max_x < best_max_x):
                    best_placements, best_n, best_max_x = cand_pls, cand_n, cand_max_x

        temperature *= 0.92

    # 5. Final full-sheet expansion of best SA strip config & alternative placement rule
    final_candidates = [
        best_block_cfg,
        _SolverConfig(
            order=best_block_cfg.order,
            angle_indices=best_block_cfg.angle_indices,
            alternate_angles=best_block_cfg.alternate_angles,
            rule="min_bound" if best_block_cfg.rule == "bottom_left" else "bottom_left",
            batch_sets=best_block_cfg.batch_sets,
        ),
    ]
    for cfg in final_candidates:
        if best_n >= n_max or time.perf_counter() >= deadline:
            break
        if cfg in evaluated_full:
            continue
        evaluated_full.add(cfg)
        cand_pls, cand_n, cand_max_x, _ = _pack_full_sheet(
            sheet, ranked_specs, rot_table, cfg, n_max, deadline
        )
        if cand_n > best_n or (cand_n == best_n and cand_max_x < best_max_x):
            best_placements, best_n, best_max_x = cand_pls, cand_n, cand_max_x

    return best_placements


__all__ = ["solve_v2"]
