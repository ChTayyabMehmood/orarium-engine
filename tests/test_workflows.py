"""Locks, strict scope, diagnostics, preferences, spreadsheets and backups."""

import base64
import copy
import io
import random
import zipfile

import pytest

from orarium_engine import history
from orarium_engine.context import EngineContext
from orarium_engine.diagnostics import PROVEN_INFEASIBLE, SolveFailure, preflight
from orarium_engine.models import Offering, Placement, Schedule, SlotWindow
from orarium_engine.regeneration import regenerate
from orarium_engine.search import SolveOptions, solve
from orarium_engine.verifier import verify_summary
from orarium_engine.xlsx import read_workbook, write_workbook

from .factories import make_problem
from .test_regeneration import example

FAST = {"time_limit_sec": 2, "restarts": 1, "pattern_variants": 1}


def keyed(schedule):
    return {(p.offering_id, p.block_index): p for p in schedule.placements}


def test_generation_keeps_locked_placements():
    problem = make_problem()
    first = solve(problem, SolveOptions(seed=1, **FAST)).schedule
    locked = dict(list(keyed(first).items())[:3])
    second = solve(problem, SolveOptions(seed=99, locked=locked, **FAST))
    assert second.report["verification"]["hard_violations"] == 0
    assert all(keyed(second.schedule)[k] == v for k, v in locked.items())


def test_generation_rejects_a_lock_that_became_illegal():
    problem = make_problem()
    first = solve(problem, SolveOptions(seed=1, **FAST)).schedule
    key, place = next(iter(keyed(first).items()))
    problem.time_grid.blocked.append(SlotWindow(place.day, [place.start_slot]))
    with pytest.raises(SolveFailure) as failure:
        solve(problem, SolveOptions(locked={key: place}, **FAST))
    assert failure.value.status == "protected_illegal"


def test_preflight_proves_impossible_room_supply_and_load():
    problem = make_problem()
    lab = next(r for r in problem.rooms if r.type == "lab")
    lab.unavailable = [SlotWindow(day, list(range(9))) for day in ("Mon", "Tue", "Wed", "Thu")]
    problem.teachers[0].max_weekly_hours = 2
    report = preflight(problem)
    assert report["status"] == PROVEN_INFEASIBLE
    codes = {i["code"] for i in report["issues"]}
    assert {"ROOM_SUPPLY", "TEACHER_WEEKLY_CAP"} <= codes
    with pytest.raises(SolveFailure) as failure:
        solve(problem, SolveOptions(**FAST))
    assert failure.value.status == PROVEN_INFEASIBLE


def test_preflight_accepts_a_solvable_problem_without_claiming_proof():
    report = preflight(make_problem())
    assert report["status"] == "no_obstacle_found"
    assert report["capacity"][0]["supply"] >= report["capacity"][0]["demand"]


def test_impossible_selection_with_locks_is_explained_and_preserves_input():
    problem, schedule = example()
    # O1 must leave Tuesday; the only other legal time collides with a locked session.
    problem.teachers[0].available_windows = [SlotWindow("Wed", [0])]
    before = copy.deepcopy((problem.to_dict(), schedule.to_dict()))
    with pytest.raises(SolveFailure, match="protected session") as failure:
        regenerate(problem, schedule, {("O1", 0), ("O2", 0)}, {("O2", 0)}, SolveOptions(time_limit_sec=1))
    assert failure.value.status == PROVEN_INFEASIBLE
    assert (problem.to_dict(), schedule.to_dict()) == before


def test_shared_session_regeneration_changes_the_minimum_number_of_blocks():
    problem, schedule = example()
    problem.offerings.append(Offering("O3", "C1", ["S1"], "T1", [1]))
    schedule.placements.append(Placement("O3", 0, "Thu", 2, [2], "R1", 1))
    problem.teachers[0].unavailable = [SlotWindow("Tue", [0])]
    everything = {("O1", 0), ("O2", 0), ("O3", 0)}
    result, report = regenerate(problem, schedule, everything, set(), SolveOptions(time_limit_sec=2))
    assert report["changed"] == 1 and report["minimal_change_proven"]
    assert keyed(result)[("O2", 0)] == keyed(schedule)[("O2", 0)]
    assert keyed(result)[("O3", 0)] == keyed(schedule)[("O3", 0)]


@pytest.mark.parametrize("order", [(("Mon", 0, 2), ("Wed", 0, 1)), (("Wed", 0, 2), ("Mon", 0, 1))])
def test_both_chronological_orders_of_a_split_pattern_are_legal(order):
    problem = make_problem()
    ctx = EngineContext(problem)
    for index, (day, start, duration) in enumerate(order):
        assert any(p.day == day and p.start_slot == start and p.duration == duration
                   for p in ctx.domains[("C4-S1", index)])


def test_course_type_specific_availability_and_preferences():
    problem = make_problem()
    teacher = problem.teachers[2]  # teaches the labs
    teacher.preferences = {
        "type_unavailable": {"lab": [{"day": "Mon", "slots": [0]}]},
        "type_avoid": {"lab": [{"day": "Tue", "slots": [1]}]},
    }
    ctx = EngineContext(problem)
    assert not any(p.day == "Mon" and 0 in p.slots for p in ctx.domains[("C3-S1", 0)])
    assert any(p.day == "Mon" and 0 in p.slots for p in ctx.domains[("C1-S1", 0)]) or teacher.teacher_id != "T1"
    assert ctx._preference_units("T3", "Tue", [0, 1, 2], "lab") == 1
    assert ctx._preference_units("T3", "Tue", [0, 1, 2], "theory") == 0
    result = solve(problem, SolveOptions(**FAST))
    place = keyed(result.schedule)[("C3-S1", 0)]
    illegal = Placement("C3-S1", 0, "Mon", 0, [0, 1, 2], place.room_id, 3)
    changed = Schedule(problem.problem_id, [illegal if (p.offering_id, p.block_index) == ("C3-S1", 0) else p
                                            for p in result.schedule.placements])
    assert "TEACHER_UNAVAILABLE" in verify_summary(problem, changed)["by_type"]


def test_idle_and_visit_terms_match_incremental_scoring():
    problem = make_problem()
    problem.teachers[0].role = "VFM"
    problem.teachers[2].preferences = {"avoid_theory_days": ["Mon"], "avoid_lab_days": ["Tue"],
                                       "type_avoid": {"lab": [{"day": "Thu", "slots": [4]}]}}
    ctx = EngineContext(problem)
    rng = random.Random(5)
    current = {k: rng.choice(d) for k, d in ctx.domains.items()}
    state = ctx.build_state(current)
    seen_idle = seen_visits = 0
    for _ in range(200):
        key = rng.choice(list(current))
        new = rng.choice(ctx.domains[key])
        incremental = ctx.evaluate_move(current, state, key, current[key], new)
        full = ctx.evaluate({**current, key: new})
        for term in ("s3_teacher_pref", "s17_teacher_idle", "s18_teacher_visits"):
            assert incremental.components[term] == full.components[term], term
        seen_idle += full.components["s17_teacher_idle"]
        seen_visits += full.components["s18_teacher_visits"]
        ctx._state_update(state, key, current[key], -1)
        ctx._state_update(state, key, new, +1)
        current[key] = new
    assert seen_idle and seen_visits


def test_four_day_target_is_soft_and_falls_back_to_five_days():
    problem = make_problem()
    problem.rules.update(hard_4day=False, max_section_daily_slots=3)
    problem.offerings.append(Offering("C2-extra", "C2", ["S1"], "T2", [2]))
    result = solve(problem, SolveOptions(**FAST))
    days = {p.day for p in result.schedule.placements if p.offering_id.endswith(("-S1", "-extra"))}
    assert len(days) == 5  # blocks 3,2,2,2,2,1 at 3 hours a day need five days
    assert result.report["verification"]["hard_violations"] == 0


def test_xlsx_round_trip_keeps_text_numbers_and_formula_like_names():
    rows = [["id", "name", "count"], ["A1", "=1+1 <&> \"q\"", 60], ["A2", "", 2.5]]
    sheets = read_workbook(write_workbook([{"name": "Data/1", "rows": rows}, {"name": "Data 1", "rows": []}]))
    assert [s["name"] for s in sheets] == ["Data 1", "Data 1 2"]
    assert sheets[0]["rows"] == [["id", "name", "count"], ["A1", "=1+1 <&> \"q\"", "60"], ["A2", "", "2.5"]]
    with zipfile.ZipFile(io.BytesIO(write_workbook([{"name": "x", "rows": rows}]))) as archive:
        assert b"<f>" not in archive.read("xl/worksheets/sheet1.xml")


def test_xlsx_reads_shared_strings_and_rejects_bad_files():
    base = write_workbook([{"name": "x", "rows": [["a"]]}])
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

    def rewrite(parts):
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(base)) as source, zipfile.ZipFile(out, "w") as target:
            for name in source.namelist():
                if name not in parts:
                    target.writestr(name, source.read(name))
            for name, text in parts.items():
                target.writestr(name, text)
        return out.getvalue()

    shared = rewrite({
        "xl/sharedStrings.xml": f'<sst xmlns="{main}"><si><r><t>he</t></r><r><t>llo</t></r></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{main}"><sheetData><row r="2">'
                                    '<c r="C2" t="s"><v>0</v></c><c r="D2"><v>50.0</v></c></row></sheetData></worksheet>',
    })
    assert read_workbook(shared)[0]["rows"] == [[], ["", "", "hello", "50"]]
    with pytest.raises(ValueError, match="readable"):
        read_workbook(b"not a workbook")
    with pytest.raises(ValueError, match="entities"):
        read_workbook(rewrite({"xl/workbook.xml": '<!DOCTYPE x [<!ENTITY a "b">]><x/>'}))


def test_workbook_reader_rejects_more_than_fifty_sheets():
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    base = write_workbook([{"name": "A", "rows": [["x"]]}, {"name": "B", "rows": [["x"]]}])
    sheets = "".join(f'<sheet name="S{i}" sheetId="{i + 1}" r:id="rId{(i % 2) + 1}"/>' for i in range(51))
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base)) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            if name == "xl/workbook.xml":
                target.writestr(name, f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                                     f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>{sheets}</sheets></workbook>')
            else:
                target.writestr(name, source.read(name))
    with pytest.raises(ValueError, match="50 sheets"):
        read_workbook(out.getvalue())


def test_backup_restore_keeps_published_and_manual_copies(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "one"))
    snapshot = {"dataset": {"meta": {"term": "Fall"}}, "schedule": None}
    history.save_version("Same", snapshot, "manual")
    history.save_version("Same", snapshot, "published")
    backup = history.export_backup()
    for entry in backup["versions"]:
        entry["created"] = "2026-01-01 00:00:00"
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "two"))
    assert history.import_backup(backup) == {"added": 2, "skipped": 0}
    assert {v["kind"] for v in history.list_versions()} == {"manual", "published"}


def test_backup_restore_adds_without_overwriting(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "one"))
    snapshot = {"dataset": {"meta": {"term": "Fall"}}, "schedule": None}
    history.save_version("Approved", snapshot)
    first = history.save_version("Auto", {"dataset": {"n": 1}}, "auto")
    assert history.save_version("Auto", {"dataset": {"n": 1}}, "auto") == first
    backup = history.export_backup()
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "two"))
    assert history.import_backup(backup) == {"added": 2, "skipped": 0}
    assert history.import_backup(backup) == {"added": 0, "skipped": 2}
    assert [v["semester"] for v in history.list_versions()] == ["", "Fall"]
    broken = copy.deepcopy(backup)
    broken["versions"].append({"name": "bad", "created": "x", "snapshot": {}})
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "three"))
    with pytest.raises(ValueError, match="entry 3"):
        history.import_backup(broken)
    assert history.list_versions() == []


def test_only_automatic_versions_are_pruned(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    history.save_version("Keep", {"dataset": {}})
    for n in range(history.AUTO_KEEP + 5):
        history.save_version("Auto", {"dataset": {"n": n}}, "auto")
    versions = history.list_versions()
    assert len(versions) == history.AUTO_KEEP + 1 and versions[-1]["name"] == "Keep"


def test_spreadsheet_endpoint_round_trip(server):
    from .test_studio_server import post

    status, written = post(server, {"sheets": [{"name": "s", "rows": [["a", 1]]}]}, path="/api/xlsx/write")
    assert status == 200
    status, read = post(server, {"content": written["content"]}, path="/api/xlsx/read")
    assert status == 200 and read["sheets"][0]["rows"] == [["a", "1"]]
    assert post(server, {"content": base64.b64encode(b"junk").decode()}, path="/api/xlsx/read")[0] == 400


def test_solve_endpoint_reports_status_and_honours_locks(server):
    from .test_studio_server import post

    problem = make_problem()
    first = solve(problem, SolveOptions(**FAST)).schedule
    lock = first.placements[0].to_dict()
    body = {"schema": "orarium.solve.request.v1", "problem": problem.to_dict(),
            "locked": [lock], "options": {"timeLimitSec": 2, "seed": 3}}
    status, result = post(server, body)
    assert status == 200, result
    assert lock in result["schedule"]["placements"]
    problem.teachers[0].max_weekly_hours = 1
    status, result = post(server, {**body, "problem": problem.to_dict(), "locked": []})
    assert status == 422 and result["status"] == PROVEN_INFEASIBLE and result["issues"]
    status, result = post(server, {"problem": problem.to_dict()}, path="/api/preflight")
    assert status == 200 and result["status"] == PROVEN_INFEASIBLE
