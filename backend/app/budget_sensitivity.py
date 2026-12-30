"""Sensitivity of the headline result to the solver's compute budget.

The optimized schedule is produced by OR-Tools under a *deterministic-time*
budget (machine-independent, so results reproduce exactly). A sceptic's second
question -- after "is it one lucky seed?" -- is "did you just throw a huge
compute budget at it?". This replays the baseline-vs-optimized simulation on one
dataset across a sweep of budgets and reports the spread, to show the win is not
bought with search time: even a tiny budget already captures most of it.

The data is generated, imported and the duration model trained **once**; only
the solver budget changes between points, because ``run_simulation`` reads the
already-trained predictions and does not touch the database. Deterministic given
its inputs.

Run it as a script to refresh the numbers and the chart:

    python -m app.budget_sensitivity --seed 42 --budgets 0.1,0.2,0.3,0.5,0.8,1.0
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean

from app.headline_robustness import _ACTOR, _seed_session
from app.services.prediction_service import train_and_apply
from app.services.simulation import run_simulation

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BUDGETS: tuple[float, ...] = (0.1, 0.2, 0.3, 0.5, 0.8, 1.0)
# The budget behind the published headline, marked on the chart for reference.
HEADLINE_BUDGET = 0.5


@dataclass
class BudgetPoint:
    """The headline gains at one solver deterministic-time budget."""

    budget: float
    overtime_reduction_pct: float
    idle_reduction_pct: float
    on_time_gain_pct_points: float
    baseline_overtime_minutes: int
    optimized_overtime_minutes: int


@dataclass
class BudgetSensitivity:
    """How the headline gains move as the solver budget is swept."""

    seed: int
    months: int
    points: list[BudgetPoint]
    overtime_reduction_min: float
    overtime_reduction_max: float
    overtime_reduction_mean: float
    # Budgets at which the optimized plan's overtime is no worse than baseline
    # (expected: all of them -- the win should never need a large budget).
    budgets_not_worse: int
    budgets: int


def run_budget_sensitivity(
    seed: int,
    budgets: Sequence[float],
    months: int = 12,
) -> BudgetSensitivity:
    """Replay the headline simulation at each budget on one dataset.

    Generates + imports + trains once, then runs the baseline-vs-optimized
    simulation at every budget in ``budgets``. ``months`` can be shrunk for a
    fast check.
    """
    if not budgets:
        raise ValueError("at least one budget is required")

    points: list[BudgetPoint] = []
    with _seed_session(seed, months) as session:
        train_and_apply(session, actor=_ACTOR)
        for budget in budgets:
            result = run_simulation(session, deterministic_time=budget)
            points.append(
                BudgetPoint(
                    budget=budget,
                    overtime_reduction_pct=result.overtime_reduction_pct,
                    idle_reduction_pct=result.idle_reduction_pct,
                    on_time_gain_pct_points=result.on_time_gain_pct_points,
                    baseline_overtime_minutes=result.baseline.overtime_minutes,
                    optimized_overtime_minutes=result.optimized.overtime_minutes,
                )
            )

    overtime_reductions = [p.overtime_reduction_pct for p in points]
    not_worse = sum(
        1 for p in points if p.optimized_overtime_minutes <= p.baseline_overtime_minutes
    )
    return BudgetSensitivity(
        seed=seed,
        months=months,
        points=points,
        overtime_reduction_min=round(min(overtime_reductions), 1),
        overtime_reduction_max=round(max(overtime_reductions), 1),
        overtime_reduction_mean=round(fmean(overtime_reductions), 1),
        budgets_not_worse=not_worse,
        budgets=len(points),
    )


def write_budget_chart(sensitivity: BudgetSensitivity, path: Path) -> None:
    """Plot overtime and idle reduction against the solver budget."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    budgets = [p.budget for p in sensitivity.points]
    overtime = [p.overtime_reduction_pct for p in sensitivity.points]
    idle = [p.idle_reduction_pct for p in sensitivity.points]

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(budgets, overtime, marker="o", color="#2a78d6", label="Overtime reduction")
    ax.plot(budgets, idle, marker="s", color="#eb6834", label="Idle reduction")
    if min(budgets) <= HEADLINE_BUDGET <= max(budgets):
        ax.axvline(
            HEADLINE_BUDGET, color="#999999", linestyle="--", linewidth=1,
            label=f"Headline budget ({HEADLINE_BUDGET})",
        )
    ax.set_xlabel("Solver budget (deterministic time per day)")
    ax.set_ylabel("Reduction vs baseline (%)")
    ax.set_title("Headline gains vs solver compute budget")
    ax.set_ylim(bottom=0)
    ax.legend()
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _parse_budgets(spec: str) -> list[float]:
    """Parse a comma-separated list of budgets, e.g. ``"0.1,0.2,0.5"``."""
    return [float(part) for part in spec.split(",") if part.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sensitivity of the headline result to the solver budget."
    )
    parser.add_argument("--seed", type=int, default=42, help="Synthetic dataset seed.")
    parser.add_argument(
        "--budgets",
        default=",".join(str(b) for b in DEFAULT_BUDGETS),
        help='Comma-separated deterministic-time budgets, e.g. "0.1,0.2,0.5".',
    )
    parser.add_argument("--months", type=int, default=12, help="Months of data.")
    parser.add_argument(
        "--chart",
        type=Path,
        default=REPO_ROOT / "docs" / "charts" / "budget_sensitivity.png",
        help="Where to write the chart PNG.",
    )
    parser.add_argument(
        "--no-chart", action="store_true", help="Skip writing the chart."
    )
    args = parser.parse_args(argv)

    budgets = _parse_budgets(args.budgets)
    sensitivity = run_budget_sensitivity(args.seed, budgets, months=args.months)

    print(f"seed {sensitivity.seed} (months={sensitivity.months})")
    for point in sensitivity.points:
        print(
            f"budget {point.budget:>4}  overtime {point.overtime_reduction_pct:+6.1f}%"
            f"  idle {point.idle_reduction_pct:+6.1f}%"
            f"  on-time {point.on_time_gain_pct_points:+5.1f} pts"
        )
    print(
        f"overtime reduction  {sensitivity.overtime_reduction_min}"
        f"-{sensitivity.overtime_reduction_max}% "
        f"(mean {sensitivity.overtime_reduction_mean}%)"
    )
    print(f"optimized not worse {sensitivity.budgets_not_worse}/{sensitivity.budgets}")

    if not args.no_chart:
        args.chart.parent.mkdir(parents=True, exist_ok=True)
        write_budget_chart(sensitivity, args.chart)
        print(f"chart written to {args.chart}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
