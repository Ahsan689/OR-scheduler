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
from dataclasses import dataclass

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
