"""Multi-seed robustness of the headline result.

The published headline (overtime down a quarter, every first case on time) comes
from a single synthetic dataset (seed 42). A sceptic's first question is whether
that is a lucky draw. This replays the *whole* pipeline -- generate -> import ->
train the duration model -> baseline-vs-optimized simulation -- on many
independent seeds and reports the spread, to show the win is a property of the
method, not of one dataset.

Each seed is self-contained: a fresh in-memory database, the same generator with
only its seed changed, and the same importer, predictor and simulation the app
itself uses. Deterministic given its inputs.

Run it as a script to refresh the numbers quoted in ``docs/results.md``:

    python -m app.headline_robustness --seeds 1-8
"""

from __future__ import annotations

import argparse
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import fmean

from orsim import SimConfig, generate_dataset, write_dataset
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.models import Base
from app.schemas.imports import ImportKind
from app.schemas.simulation import SimulationResult
from app.services.importer import import_table, parse_table
from app.services.prediction_service import train_and_apply
from app.services.simulation import run_simulation

_ACTOR = "headline-robustness"
# Catalogs must be imported before the rows that reference them by code.
_IMPORT_ORDER = (
    ImportKind.HOSPITALS,
    ImportKind.ROOMS,
    ImportKind.SURGEONS,
    ImportKind.STAFF,
    ImportKind.PROCEDURES,
    ImportKind.CASES,
    ImportKind.BLOCK_TIMES,
)


@dataclass
class HeadlineRobustness:
    """Spread of the headline gains across independent synthetic seeds."""

    seeds: int
    months: int
    overtime_reduction_mean: float
    overtime_reduction_min: float
    overtime_reduction_max: float
    on_time_gain_mean: float
    on_time_gain_min: float
    idle_reduction_mean: float
    idle_reduction_min: float
    # Seeds on which the optimized plan's overtime is no worse than the baseline.
    # Expected to equal ``seeds`` -- a guard that the method never backfires.
    seeds_not_worse: int


def _simulate_one_seed(
    seed: int, months: int, deterministic_time: float
) -> SimulationResult:
    """Generate a dataset for one seed and run the full baseline-vs-optimized flow."""
    config = replace(SimConfig(), seed=seed, months=months)
    dataset = generate_dataset(config)

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_dataset(dataset, Path(tmp))
            with Session(engine) as session:
                for kind in _IMPORT_ORDER:
                    path = paths[kind.value]
                    rows = parse_table(path.read_bytes(), path.name)
                    import_table(session, kind, rows, actor=_ACTOR)
                train_and_apply(session, actor=_ACTOR)
                return run_simulation(session, deterministic_time=deterministic_time)
    finally:
        engine.dispose()


def run_headline_robustness(
    seeds: Sequence[int],
    months: int = 12,
    deterministic_time: float = 0.2,
) -> HeadlineRobustness:
    """Replay the headline pipeline once per seed and summarise the spread.

    ``deterministic_time`` is the per-day solver budget; the sweep uses a lighter
    one than the headline figure (the gains are structural, so the reduction
    holds) to keep a many-seed run affordable. ``months`` can be shrunk for a
    fast check.
    """
    if not seeds:
        raise ValueError("at least one seed is required")

    overtime_reductions: list[float] = []
    on_time_gains: list[float] = []
    idle_reductions: list[float] = []
    not_worse = 0
    for seed in seeds:
        result = _simulate_one_seed(seed, months, deterministic_time)
        overtime_reductions.append(result.overtime_reduction_pct)
        on_time_gains.append(result.on_time_gain_pct_points)
        idle_reductions.append(result.idle_reduction_pct)
        if result.optimized.overtime_minutes <= result.baseline.overtime_minutes:
            not_worse += 1

    return HeadlineRobustness(
        seeds=len(seeds),
        months=months,
        overtime_reduction_mean=round(fmean(overtime_reductions), 1),
        overtime_reduction_min=round(min(overtime_reductions), 1),
        overtime_reduction_max=round(max(overtime_reductions), 1),
        on_time_gain_mean=round(fmean(on_time_gains), 1),
        on_time_gain_min=round(min(on_time_gains), 1),
        idle_reduction_mean=round(fmean(idle_reductions), 1),
        idle_reduction_min=round(min(idle_reductions), 1),
        seeds_not_worse=not_worse,
    )


def _parse_seeds(spec: str) -> list[int]:
    """Parse ``"1-8"`` or ``"1,4,7"`` (or a mix) into a list of seeds."""
    seeds: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            seeds.extend(range(int(lo), int(hi) + 1))
        elif part:
            seeds.append(int(part))
    return seeds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Headline multi-seed robustness.")
    parser.add_argument("--seeds", default="1-8", help='e.g. "1-8" or "1,4,7".')
    parser.add_argument("--months", type=int, default=12, help="Months of data per seed.")
    parser.add_argument(
        "--budget", type=float, default=0.2, help="Per-day solver deterministic-time budget."
    )
    args = parser.parse_args(argv)

    seeds = _parse_seeds(args.seeds)
    result = run_headline_robustness(seeds, months=args.months, deterministic_time=args.budget)

    print(f"seeds {result.seeds} (months={result.months})")
    print(
        f"overtime reduction  {result.overtime_reduction_min}"
        f"-{result.overtime_reduction_max}% (mean {result.overtime_reduction_mean}%)"
    )
    print(
        f"on-time gain        min {result.on_time_gain_min} "
        f"(mean {result.on_time_gain_mean}) pts"
    )
    print(
        f"idle reduction      min {result.idle_reduction_min}% "
        f"(mean {result.idle_reduction_mean}%)"
    )
    print(f"optimized not worse {result.seeds_not_worse}/{result.seeds}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
