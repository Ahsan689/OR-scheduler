"""Tests for shared-equipment contention handling."""

import pytest

from app.services.contention import (
    ContentionConfig,
    simulate_contention,
    simulate_contention_robustness,
)

# A small, fast scenario: few days and a short deterministic search budget keep
# the test quick while still exercising the real baseline-vs-optimized path.
FAST = ContentionConfig(days=6, deterministic_time=0.3)


def test_coordination_reduces_idle_and_overtime() -> None:
    result = simulate_contention(FAST)

    assert result.days == 6
    assert result.cases == 6 * FAST.rooms * FAST.cases_per_room

    # Coordinating the shared unit keeps rooms busy instead of waiting on it, so
    # the optimized plan has clearly less idle than uncoordinated per-room plans.
    assert result.optimized_idle_minutes < result.baseline_idle_minutes
    assert result.idle_reduction_pct > 0

    # The optimizer warm-starts from the baseline, so it can never do worse than
    # naive scheduling on overtime (the dominant objective term).
    assert result.optimized_overtime_minutes <= result.baseline_overtime_minutes


def test_results_are_reproducible() -> None:
    # Deterministic search budget -> identical results across runs/machines.
    a = simulate_contention(FAST)
    b = simulate_contention(FAST)
    assert (a.optimized_idle_minutes, a.optimized_overtime_minutes) == (
        b.optimized_idle_minutes,
        b.optimized_overtime_minutes,
    )


def test_no_contention_is_handled() -> None:
    # With no equipment demand there is nothing to coordinate; it must not crash.
    result = simulate_contention(
        ContentionConfig(days=3, equipment_fraction=0.0, deterministic_time=0.3)
    )
    assert result.days == 3
    assert result.baseline_idle_minutes >= 0


def test_robustness_win_holds_across_seeds() -> None:
    light = ContentionConfig(days=4, deterministic_time=0.3)
    r = simulate_contention_robustness([1, 2, 3, 4, 5], config=light)

    assert r.seeds == 5
    # The warm-start guarantee must hold on every seed, end to end.
    assert r.seeds_not_worse == 5
    # Coordination helps on average, and min/mean/max are internally ordered.
    assert r.idle_reduction_mean > 0
    assert r.idle_reduction_min <= r.idle_reduction_mean <= r.idle_reduction_max
    assert (
        r.overtime_reduction_min
        <= r.overtime_reduction_mean
        <= r.overtime_reduction_max
    )


def test_robustness_requires_a_seed() -> None:
    with pytest.raises(ValueError):
        simulate_contention_robustness([])
