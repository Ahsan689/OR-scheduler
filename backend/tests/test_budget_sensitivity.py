"""Tests for the solver-budget sensitivity sweep."""

import pytest

from app.budget_sensitivity import (
    _parse_budgets,
    run_budget_sensitivity,
)

# One month of data keeps the generate -> import -> train pipeline fast while
# still exercising every real step; two small budgets exercise the sweep.
FAST_MONTHS = 1
FAST_BUDGETS = [0.1, 0.2]


def test_parse_budgets() -> None:
    assert _parse_budgets("0.1,0.2,0.5") == [0.1, 0.2, 0.5]
    assert _parse_budgets("0.5") == [0.5]
    # Blank parts (e.g. a trailing comma) are ignored.
    assert _parse_budgets("0.1, ,0.3") == [0.1, 0.3]


def test_requires_a_budget() -> None:
    with pytest.raises(ValueError):
        run_budget_sensitivity(1, [])


def test_win_holds_across_budgets() -> None:
    result = run_budget_sensitivity(1, FAST_BUDGETS, months=FAST_MONTHS)

    assert result.seed == 1
    assert result.months == FAST_MONTHS
    assert result.budgets == len(FAST_BUDGETS)
    assert [p.budget for p in result.points] == FAST_BUDGETS
    # The overtime win is structural, not bought with search time: it must hold
    # -- and the optimizer must never do worse than baseline -- at every budget.
    assert result.budgets_not_worse == len(FAST_BUDGETS)
    assert result.overtime_reduction_min > 0
    # min/mean/max are internally ordered.
    assert (
        result.overtime_reduction_min
        <= result.overtime_reduction_mean
        <= result.overtime_reduction_max
    )
