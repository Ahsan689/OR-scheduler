"""Shared-equipment contention: where global optimization clearly wins.

Some cases need a scarce piece of equipment (e.g. one imaging unit / robot) that
is shared across rooms. Uncoordinated, room-by-room manual scheduling plans each
room as if the equipment were always free; at execution time two rooms collide
over the one unit and the loser waits, cascading delays down its room. The
OR-Tools model plans equipment use globally, interleaving the shared-equipment
cases so no room stalls.

This is a self-contained what-if simulation (deterministic, programmatic
scenarios), not tied to the stored dataset.
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from statistics import fmean

from app.services.solver import CaseInput, SolverConfig, evaluate, solve_day

Interval = tuple[int, int]
EQUIPMENT = "imaging"


@dataclass(frozen=True)
class ContentionConfig:
    seed: int = 7
    days: int = 60
    rooms: int = 3
    cases_per_room: int = 4
    base_duration: int = 90
    duration_jitter: int = 15
    turnover: int = 25
    day_close: int = 480
    equipment_units: int = 1
    # High shared-unit demand makes the single unit the binding bottleneck, so
    # uncoordinated room-by-room plans stall waiting on it and coordination has
    # real room to win. A mild demand would make the scenario uninteresting.
    equipment_fraction: float = 0.6
    # Deterministic (machine-independent) search budget; see SolverConfig.
    deterministic_time: float = 1.5


@dataclass
class ContentionResult:
    days: int
    cases: int
    equipment_units: int
    baseline_overtime_minutes: int
    optimized_overtime_minutes: int
    baseline_idle_minutes: int
    optimized_idle_minutes: int
    overtime_reduction_pct: float
    idle_reduction_pct: float


@dataclass(frozen=True)
class _Case:
    case_id: int
    room: int  # round-robin room used by the uncoordinated baseline
    duration: int
    needs_equipment: bool


def _make_day(rng: random.Random, config: ContentionConfig, start_id: int) -> list[_Case]:
    cases: list[_Case] = []
    cid = start_id
    for room in range(config.rooms):
        for _ in range(config.cases_per_room):
            jitter = rng.randint(-config.duration_jitter, config.duration_jitter)
            cases.append(
                _Case(
                    case_id=cid,
                    room=room,
                    duration=max(30, config.base_duration + jitter),
                    needs_equipment=rng.random() < config.equipment_fraction,
                )
            )
            cid += 1
    return cases


@dataclass
class _Baseline:
    overtime: int
    idle: int
    # case_id -> (room_index, start_minutes); a feasible plan the solver warm-starts from.
    placement: dict[int, tuple[int, int]]


def _baseline(day: list[_Case], config: ContentionConfig) -> _Baseline:
    """Per-room plans that ignore the shared unit, executed with it serialized.

    Equipment capacity is treated as one unit here (the common, hardest case).
    Returns the realized placement too, so the optimizer can warm-start from it.
    """
    # Per-room planned start, in input order (ignores equipment entirely).
    planned_start: dict[int, int] = {}
    room_clock = [0] * config.rooms
    for case in day:
        planned_start[case.case_id] = room_clock[case.room]
        room_clock[case.room] += case.duration + config.turnover

    realized_room = [0] * config.rooms
    equipment_free = 0
    rooms: dict[int, list[Interval]] = defaultdict(list)
    placement: dict[int, tuple[int, int]] = {}
    for case in sorted(day, key=lambda c: (planned_start[c.case_id], c.case_id)):
        start = realized_room[case.room]
        if case.needs_equipment:
            start = max(start, equipment_free)
        end = start + case.duration
        rooms[case.room].append((start, end))
        placement[case.case_id] = (case.room, start)
        realized_room[case.room] = end + config.turnover
        if case.needs_equipment:
            equipment_free = end
    overtime, idle, _ = evaluate(rooms, config.day_close, config.turnover)
    return _Baseline(overtime=overtime, idle=idle, placement=placement)


def _optimized(
    day: list[_Case], config: ContentionConfig, hint: dict[int, tuple[int, int]]
) -> tuple[int, int]:
    solver_config = SolverConfig(
        turnover_minutes=config.turnover,
        day_close_minutes=config.day_close,
        deterministic_time=config.deterministic_time,
    )
    inputs = [
        CaseInput(
            case_id=c.case_id,
            surgeon_id=c.case_id,  # unique -> rooms are free to choose
            duration_minutes=c.duration,
            resources=(EQUIPMENT,) if c.needs_equipment else (),
        )
        for c in day
    ]
    # Warm-start from the uncoordinated baseline: the solver can only improve on
    # it, so the optimized plan is never worse than naive scheduling.
    schedule = solve_day(
        inputs,
        num_rooms=config.rooms,
        config=solver_config,
        equipment_capacity={EQUIPMENT: config.equipment_units},
        hint=hint,
    )
    rooms: dict[int, list[Interval]] = defaultdict(list)
    for a in schedule.assignments:
        rooms[a.room_index].append((a.start_minutes, a.end_minutes))
    overtime, idle, _ = evaluate(rooms, config.day_close, config.turnover)
    return overtime, idle


def simulate_contention(config: ContentionConfig | None = None) -> ContentionResult:
    config = config or ContentionConfig()
    rng = random.Random(config.seed)

    base_ot = base_idle = opt_ot = opt_idle = 0
    total_cases = 0
    next_id = 0
    for _ in range(config.days):
        day = _make_day(rng, config, next_id)
        next_id += len(day)
        total_cases += len(day)

        base = _baseline(day, config)
        o_ot, o_idle = _optimized(day, config, hint=base.placement)
        base_ot += base.overtime
        base_idle += base.idle
        opt_ot += o_ot
        opt_idle += o_idle

    def reduction(baseline: int, optimized: int) -> float:
        return round(100.0 * (baseline - optimized) / baseline, 1) if baseline else 0.0

    return ContentionResult(
        days=config.days,
        cases=total_cases,
        equipment_units=config.equipment_units,
        baseline_overtime_minutes=base_ot,
        optimized_overtime_minutes=opt_ot,
        baseline_idle_minutes=base_idle,
        optimized_idle_minutes=opt_idle,
        overtime_reduction_pct=reduction(base_ot, opt_ot),
        idle_reduction_pct=reduction(base_idle, opt_idle),
    )


@dataclass
class ContentionRobustness:
    """Spread of the coordination win across independent synthetic seeds.

    A single scenario could be a lucky draw. Running the same experiment on many
    seeds and reporting the range (not just a mean) shows the win is structural:
    if the minimum reduction across seeds is still clearly positive, coordinating
    the shared unit helps on every dataset, not just the showcased one.
    """

    seeds: int
    idle_reduction_mean: float
    idle_reduction_min: float
    idle_reduction_max: float
    overtime_reduction_mean: float
    overtime_reduction_min: float
    overtime_reduction_max: float
    # Seeds on which the optimized plan's overtime is no worse than the baseline.
    # The warm start guarantees this, so it should equal ``seeds`` -- a regression
    # guard that the guarantee actually holds end to end.
    seeds_not_worse: int


def simulate_contention_robustness(
    seeds: Sequence[int],
    config: ContentionConfig | None = None,
) -> ContentionRobustness:
    """Replay the contention scenario once per seed and summarise the spread.

    ``config`` is used for every seed with only its ``seed`` field replaced, so
    the runs differ solely in the random draw. Use a lighter ``config`` (fewer
    days, smaller search budget) here than for the headline figure: the point is
    the *consistency* of the win across seeds, not a single precise number.
    """
    if not seeds:
        raise ValueError("at least one seed is required")
    base = config or ContentionConfig()

    idle_reductions: list[float] = []
    overtime_reductions: list[float] = []
    not_worse = 0
    for seed in seeds:
        result = simulate_contention(replace(base, seed=seed))
        idle_reductions.append(result.idle_reduction_pct)
        overtime_reductions.append(result.overtime_reduction_pct)
        if result.optimized_overtime_minutes <= result.baseline_overtime_minutes:
            not_worse += 1

    return ContentionRobustness(
        seeds=len(seeds),
        idle_reduction_mean=round(fmean(idle_reductions), 1),
        idle_reduction_min=round(min(idle_reductions), 1),
        idle_reduction_max=round(max(idle_reductions), 1),
        overtime_reduction_mean=round(fmean(overtime_reductions), 1),
        overtime_reduction_min=round(min(overtime_reductions), 1),
        overtime_reduction_max=round(max(overtime_reductions), 1),
        seeds_not_worse=not_worse,
    )
