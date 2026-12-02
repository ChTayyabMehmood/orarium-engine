"""Selective regeneration preserves protected placements and the input."""

import copy

import pytest

from orarium_engine.models import (
    Offering,
    Placement,
    Schedule,
    Section,
    SlotWindow,
    Teacher,
)
from orarium_engine.regeneration import regenerate
from orarium_engine.search import SolveOptions

from .test_parity import make_problem


def example():
    problem = make_problem()
    problem.offerings.append(Offering('O2', 'C1', ['S1'], 'T1', [1]))
    schedule = Schedule(problem.problem_id, [
        Placement('O1', 0, 'Tue', 0, [0], 'R1', 1),
        Placement('O2', 0, 'Wed', 0, [0], 'R1', 1),
    ])
    return problem, schedule


def test_regeneration_moves_only_selected_session():
    problem, schedule = example()
    before = copy.deepcopy(schedule.to_dict())
    problem.teachers[0].unavailable = [SlotWindow('Tue', [0])]
    result, report = regenerate(problem, schedule, {('O1', 0)}, set(),
                                SolveOptions(time_limit_sec=1))
    assert result.placements[1] == schedule.placements[1]
    assert result.placements[0] != schedule.placements[0]
    assert schedule.to_dict() == before
    assert report['verification']['hard_violations'] == 0


def test_failed_regeneration_preserves_original():
    problem, schedule = example()
    before = copy.deepcopy(schedule.to_dict())
    problem.teachers[0].unavailable = [SlotWindow(day, list(range(6))) for day in problem.time_grid.days]
    with pytest.raises(ValueError):
        regenerate(problem, schedule, {('O1', 0)}, set(), SolveOptions(time_limit_sec=1))
    assert schedule.to_dict() == before


def test_locked_selected_session_is_preserved():
    problem, schedule = example()
    with pytest.raises(ValueError, match='locked'):
        regenerate(problem, schedule, {('O1', 0)}, {('O1', 0)}, SolveOptions(time_limit_sec=1))


def test_regeneration_prefers_fewer_changes():
    problem, schedule = example()
    problem.teachers[0].unavailable = [SlotWindow('Tue', [0])]
    result, report = regenerate(problem, schedule, {('O1', 0), ('O2', 0)}, set(),
                                SolveOptions(time_limit_sec=1, tabu_iterations=1000))
    assert result.placements[1] == schedule.placements[1]
    assert report['changed'] == 1


def test_shared_scope_preserves_locked_and_unrelated_assignments():
    problem, schedule = example()
    problem.sections.append(Section('S2', 'BSCS', 5, 'B', 15, 4))
    problem.teachers.append(Teacher('T2', 'T2'))
    problem.offerings[0].section_ids.append('S2')
    problem.offerings.append(Offering('O3', 'C1', ['S2'], 'T2', [1]))
    schedule.placements.append(Placement('O3', 0, 'Thu', 1, [1], 'R1', 1))
    original = copy.deepcopy(schedule.to_dict())
    problem.teachers[0].unavailable = [SlotWindow('Tue', [0])]
    selected = {('O1', 0), ('O2', 0)}
    result, report = regenerate(problem, schedule, selected, {('O2', 0)},
                                SolveOptions(time_limit_sec=1))
    result_map = {(p.offering_id, p.block_index): p for p in result.placements}
    assert result_map[('O1', 0)] != schedule.placements[0]
    assert result_map[('O2', 0)] == schedule.placements[1]
    assert result_map[('O3', 0)] == schedule.placements[2]
    assert report['verification']['hard_violations'] == 0
    assert schedule.to_dict() == original
