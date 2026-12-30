"""Tests for the headline multi-seed robustness sweep."""

import pytest

from app.headline_robustness import (
    _parse_seeds,
    run_headline_robustness,
    run_predictor_robustness,
)

# A deliberately tiny scenario: one month of data and a short solver budget keep
# the full generate -> import -> train -> simulate pipeline fast while still
# exercising every real step.
FAST_MONTHS = 1
FAST_BUDGET = 0.1


def test_parse_seeds_ranges_and_lists() -> None:
    assert _parse_seeds("1-4") == [1, 2, 3, 4]
    assert _parse_seeds("1,4,7") == [1, 4, 7]
    assert _parse_seeds("1-3,10") == [1, 2, 3, 10]
    assert _parse_seeds("5") == [5]


def test_requires_a_seed() -> None:
    with pytest.raises(ValueError):
        run_headline_robustness([])
    with pytest.raises(ValueError):
        run_predictor_robustness([])


def test_predictor_robustness_model_beats_estimates() -> None:
    # Fast: generate -> import -> train only (no scheduling).
    result = run_predictor_robustness([1, 2], months=FAST_MONTHS)

    assert result.seeds == 2
    assert result.months == FAST_MONTHS
    # The model must beat the surgeon's own estimate on both seeds.
    assert result.seeds_model_wins == 2
    assert result.model_mae_mean < result.surgeon_mae_mean
    assert result.improvement_mean > 0
    assert (
        result.improvement_min <= result.improvement_mean <= result.improvement_max
    )


def test_pipeline_runs_and_win_holds_across_seeds() -> None:
    result = run_headline_robustness(
        [1, 2], months=FAST_MONTHS, deterministic_time=FAST_BUDGET
    )

    assert result.seeds == 2
    assert result.months == 1
    # The optimizer starts every room on time and reclaims cancellation gaps, so
    # on even a tiny dataset the overtime win must hold on both seeds.
    assert result.seeds_not_worse == 2
    assert result.overtime_reduction_mean > 0
    assert result.on_time_gain_min > 0
    # min/mean/max are internally ordered.
    assert (
        result.overtime_reduction_min
        <= result.overtime_reduction_mean
        <= result.overtime_reduction_max
    )
