"""Early starts, corrective editing, publishing and the exported workbook."""

import io
import re
import zipfile
from pathlib import Path

import pytest

from orarium_engine.context import EngineContext
from orarium_engine.diagnostics import PROVEN_INFEASIBLE, SolveFailure
from orarium_engine.editing import check, placement_options
from orarium_engine.history import list_versions
from orarium_engine.models import DEFAULT_RULES, Offering, Placement, Schedule
from orarium_engine.regeneration import regenerate
from orarium_engine.search import SolveOptions, polish_early_starts, solve
from orarium_engine.xlsx import STYLES, read_workbook, write_workbook

from .test_parity import make_problem
from .test_regeneration import example
from .test_studio_server import post

WEIGHT = DEFAULT_RULES["weights"]["s19_early_start"]


def one_block(duration, start, **rules):
    problem = make_problem()
    problem.offerings = [Offering("O1", "C1", ["S1"], "T1", [duration])]
    problem.courses[0].required_weekly_slots = duration
    problem.rules.update(rules)
    ctx = EngineContext(problem)
    placement = Placement("O1", 0, "Tue", start, list(range(start, start + duration)), "R1", duration)
    return ctx, {("O1", 0): placement}


def early(ctx, placements):
    return ctx.evaluate(placements).components["s19_early_start"]


def test_short_days_should_start_early():
    # The preferred start is the second period; each later hour costs once, and
    # a day of one or two hours counts double.
    assert early(*one_block(3, 1)) == 0
    assert early(*one_block(3, 3)) == 2 * WEIGHT
    assert early(*one_block(2, 3)) == 4 * WEIGHT
    assert early(*one_block(3, 3, short_day_hours=2)) == 0
    assert early(*one_block(3, 3, early_start_slot=3)) == 0


def test_early_start_never_outweighs_a_fifth_day():
    ctx, placements = one_block(1, 5, weights={"s19_early_start": 500})
    assert early(ctx, placements) == ctx.weights["s8_extra_day"] - 1


def test_incremental_score_includes_the_early_start():
    for start in (0, 3):
        ctx, placements = one_block(2, start)
        full = ctx.evaluate(placements)
        incremental = ctx._score_state(ctx.build_state(placements), len(placements))
        assert incremental.components["s19_early_start"] == full.components["s19_early_start"]
        assert incremental.total == full.total


def test_polish_pulls_a_late_short_day_to_the_morning():
    ctx, placements = one_block(2, 4)
    polished = polish_early_starts(ctx, placements, float("inf"))
    assert early(ctx, polished) == 0
    assert ctx.evaluate(polished).hard == 0


def test_solver_starts_a_lone_class_early():
    problem = make_problem()
    result = solve(problem, SolveOptions(seed=1, time_limit_sec=1))
    assert result.schedule.placements[0].start_slot <= 1


def test_check_explains_problems_in_plain_words():
    problem, schedule = example()
    schedule.placements[1] = Placement("O2", 0, "Tue", 0, [0], "R1", 1)
    result = check(problem, schedule)
    assert result["hard_violations"] > 0
    assert any("two classes at Tue" in v["message"] for v in result["violations"])
    assert ["O1", 0] in result["broken"] and ["O2", 0] in result["broken"]


def test_a_change_is_judged_by_what_it_newly_breaks():
    problem, schedule = example()
    broken = Schedule(problem.problem_id, [schedule.placements[0], Placement("O2", 0, "Tue", 0, [0], "R1", 1)])
    # Correcting the clash introduces nothing, although the starting point is invalid.
    assert check(problem, schedule, broken)["introduced"] == []
    assert check(problem, broken, schedule)["introduced"]


def test_placement_options_offer_only_harmless_places():
    problem, schedule = example()
    result = placement_options(problem, schedule, ("O1", 0))
    cells = {(c["day"], c["start"]): c for c in result["cells"]}
    assert cells[("Tue", 0)]["rooms"] == ["R1"]
    assert cells[("Wed", 0)]["rooms"] == [] and "two classes" in " ".join(cells[("Wed", 0)]["reasons"])
    assert cells[("Mon", 0)]["rooms"] == []  # the course is unavailable then
    for (day, start), cell in cells.items():
        for room in cell["rooms"]:
            trial = Schedule(problem.problem_id, [Placement("O1", 0, day, start, [start], room, 1), schedule.placements[1]])
            assert check(problem, trial)["hard_violations"] == 0
    with pytest.raises(SolveFailure):
        placement_options(problem, schedule, ("nobody", 0))


def test_placement_options_ignore_unfinished_siblings_but_keep_split_days():
    problem, _ = example()
    problem.courses[0].credit_hours = 2
    problem.courses[0].required_weekly_slots = 2
    for offering in problem.offerings:
        offering.block_pattern = [1, 1]
    partial = Schedule(problem.problem_id, [Placement("O1", 0, "Tue", 0, [0], "R1", 1)])
    result = placement_options(problem, partial, ("O1", 1))
    cells = {(c["day"], c["start"]): c for c in result["cells"]}
    # The second block still has legal days: incomplete weekly hours and the
    # unplaced block itself are not "new" conflicts caused by the trial.
    assert any(c["rooms"] for c in result["cells"])
    assert cells[("Wed", 0)]["rooms"] == ["R1"]
    # Two blocks of one split offering may not share a day.
    assert cells[("Tue", 0)]["rooms"] == []
    assert "different days" in " ".join(cells[("Tue", 0)]["reasons"])


def test_regeneration_places_a_missing_class_without_moving_others():
    problem, schedule = example()
    partial = Schedule(problem.problem_id, schedule.placements[:1])
    result, report = regenerate(problem, partial, {("O2", 0)}, set(), SolveOptions(time_limit_sec=1))
    assert report["added"] == 1 and report["changed"] == 0
    assert result.placements[0] == schedule.placements[0]
    with pytest.raises(SolveFailure, match="unplaced"):
        regenerate(problem, partial, {("O1", 0)}, set(), SolveOptions(time_limit_sec=1))


def test_regeneration_can_be_asked_for_another_time():
    problem, schedule = example()
    result, report = regenerate(problem, schedule, {("O1", 0), ("O2", 0)}, set(),
                                SolveOptions(time_limit_sec=1), {("O1", 0)})
    first = next(p for p in result.placements if p.offering_id == "O1")
    assert (first.day, first.start_slot) != ("Tue", 0)
    assert report["changed"] == 1
    with pytest.raises(SolveFailure):
        regenerate(problem, schedule, {("O1", 0)}, set(), SolveOptions(time_limit_sec=1), {("O2", 0)})


def test_another_time_reports_when_there_is_none():
    problem, schedule = example()
    problem.offerings[0].fixed_time = ["Tue", 0]
    with pytest.raises(SolveFailure) as failure:
        regenerate(problem, schedule, {("O1", 0)}, set(), SolveOptions(time_limit_sec=1), {("O1", 0)})
    assert failure.value.status == PROVEN_INFEASIBLE


def publish_request(problem, schedule):
    sessions = [{"offeringId": p.offering_id, "blockIndex": p.block_index, "day": p.day, "startSlot": p.start_slot,
                 "slots": p.slots, "roomId": p.room_id, "duration": p.duration} for p in schedule.placements]
    dataset = {
        "meta": {"term": "Test"},
        "timeGrid": {**problem.time_grid.to_dict(), "labWindows": problem.time_grid.lab_windows},
        "rooms": [{"id": "R1", "name": "Room", "type": "lecture", "capacity": 50}],
        "teachers": [{"id": "T1", "name": "Teacher"}],
        "sections": [{"id": "S1", "label": "Section", "strength": 30}],
        "courses": [{"id": o.course_id + o.offering_id, "type": "lecture", "creditHours": 1,
                     "contactHours": 1} for o in problem.offerings],
        "assignments": [{"id": o.offering_id, "courseId": o.course_id + o.offering_id,
                         "teacherId": o.teacher_id, "sectionIds": o.section_ids,
                         "blockPattern": o.block_pattern} for o in problem.offerings],
    }
    return {"name": "Week", "snapshot": {"dataset": dataset, "schedule": {"sessions": sessions}}}


def test_only_a_valid_complete_timetable_can_be_published(server):
    problem, schedule = example()
    clash = Schedule(problem.problem_id, [schedule.placements[0], Placement("O2", 0, "Tue", 0, [0], "R1", 1)])
    for bad in (clash, Schedule(problem.problem_id, schedule.placements[:1])):
        status, result = post(server, publish_request(problem, bad), path="/api/publish")
        assert status == 422 and result["status"] == "violations"
    assert list_versions() == []
    # The generic route cannot create a published version.
    status, _ = post(server, {"name": "x", "kind": "published", "snapshot": publish_request(problem, clash)["snapshot"]},
                     path="/api/versions")
    assert status == 400
    status, _ = post(server, publish_request(problem, schedule), path="/api/publish")
    assert status == 201
    assert [v["kind"] for v in list_versions()] == ["published"]


def test_editing_endpoints(server):
    problem, schedule = example()
    body = {"problem": problem.to_dict(), "schedule": schedule.to_dict()}
    status, result = post(server, body, path="/api/check")
    assert status == 200 and result["hard_violations"] == 0
    status, result = post(server, {**body, "block": ["O1", 0]}, path="/api/options")
    assert status == 200 and result["current"]["day"] == "Tue"


def test_workbook_layout_is_written_and_still_readable():
    sheet = {"name": "Week", "rows": [["Title"], ["Time", "Mon"], ["08:00", "CS\nRoom"], ["09:00", ""]],
             "styles": {"A1": "title", "B3": "lab", "B4": "lab"}, "merges": ["B3:B4"], "widths": [14, 28],
             "pageBreaks": [2], "freeze": 2, "landscape": True, "headerRows": []}
    content = write_workbook([sheet])
    with zipfile.ZipFile(io.BytesIO(content)) as book:
        xml = book.read("xl/worksheets/sheet1.xml").decode()
    assert '<mergeCell ref="B3:B4"/>' in xml and 'orientation="landscape"' in xml
    assert f's="{STYLES["lab"]}"' in xml and "rowBreaks" in xml
    assert read_workbook(content)[0]["rows"][2] == ["08:00", "CS\nRoom"]
    # A malformed cell reference is left out rather than written into the file.
    with zipfile.ZipFile(io.BytesIO(write_workbook([{**sheet, "merges": ['A1"/><x']}]))) as book:
        assert "mergeCell" not in book.read("xl/worksheets/sheet1.xml").decode()


def test_studio_and_engine_share_the_default_weights():
    source = (Path(__file__).resolve().parents[1] / "frontend" / "js" / "priorities.mjs").read_text()
    studio = {name: int(value) for name, value in re.findall(r"\b(s\d+_\w+): (\d+)", source)}
    engine = {name: value for name, value in DEFAULT_RULES["weights"].items() if name in studio}
    assert studio == engine
    assert "s19_early_start" in studio


def test_published_workbook_requires_department_review_and_uses_saved_capacities(server):
    problem, schedule = example()
    request = publish_request(problem, schedule)
    snapshot = request["snapshot"]
    snapshot["dataset"]["meta"]["importReview"] = {"sourceRows": 2}
    status, _ = post(server, request, path="/api/publish")
    assert status == 400 and not list_versions()

    snapshot["schedule"]["published"] = {"sourceReviewed": True}
    snapshot["dataset"]["rooms"][0]["capacity"] = 10
    request["problem"] = problem.to_dict()
    status, result = post(server, request, path="/api/publish")
    assert status == 422 and any(issue["type"] == "ROOM_CAPACITY" for issue in result["issues"])
    assert not list_versions()


def test_consecutive_teacher_limit_applies_to_verifier_and_search():
    problem, schedule = example()
    problem.teachers[0].max_consecutive_hours = 1
    schedule.placements[1] = Placement("O2", 0, "Tue", 1, [1], "R1", 1)
    assert any(v["type"] == "TEACHER_CONSECUTIVE_CAP" for v in check(problem, schedule)["violations"])
    repaired, report = regenerate(problem, schedule, {("O2", 0)}, {("O1", 0)},
                                  SolveOptions(time_limit_sec=1))
    assert repaired.placements[0] == schedule.placements[0]
    assert report["verification"]["hard_violations"] == 0
