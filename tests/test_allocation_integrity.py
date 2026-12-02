"""Teaching allocations survive Studio normalisation, conversion and solving."""

import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from examples.studio_dataset_to_problem import convert
from orarium_engine.context import EngineContext
from orarium_engine.diagnostics import PROVEN_INFEASIBLE, preflight
from orarium_engine.models import Problem
from orarium_engine.search import SolveOptions, solve
from orarium_engine.verifier import verify_summary

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "studio-26-sections.json"


def compile_in_studio(path: Path) -> Problem:
    script = """
      import fs from 'node:fs';
      import { normalizeDataset } from './frontend/js/model.mjs';
      import { compileEngineProblem } from './frontend/js/engine.mjs';
      const raw = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
      console.log(JSON.stringify(compileEngineProblem(normalizeDataset(raw))));
    """
    done = subprocess.run(["node", "--input-type=module", "-e", script, str(path)], cwd=ROOT,
                          text=True, capture_output=True, check=True, timeout=30)
    return Problem.from_dict(json.loads(done.stdout))


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for the Studio contract test")
def test_department_fixture_keeps_every_allocation_and_contact_hour():
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    hours = {c["id"]: (3 if c.get("type") == "lab" else c["contactHours"]) for c in raw["courses"]}
    problem = compile_in_studio(FIXTURE)

    def source(a):
        return (a.get("id") or a.get("offeringId"), a["courseId"], a["teacherId"],
                tuple(sorted(a["sectionIds"])), a.get("studentCount"))

    assert Counter(map(source, raw["assignments"])) == Counter(
        (o.offering_id, o.course_id, o.teacher_id, tuple(sorted(o.section_ids)), o.student_count)
        for o in problem.offerings)
    assert all(sum(o.block_pattern) == hours[o.course_id] for o in problem.offerings)

    # As written, one teacher has six 3-hour labs but a 5-hour daily cap: only
    # one lab fits per day, so a five-day week cannot hold them.
    report = preflight(problem)
    assert report["status"] == PROVEN_INFEASIBLE
    assert [(i["code"], i["teacher"], i["needed"], i["available"]) for i in report["issues"]] == [
        ("TEACHER_TIME", "T-NADIA-ALI", 18, 15)]
    next(t for t in problem.teachers if t.teacher_id == "T-NADIA-ALI").max_daily_hours = 6
    problem.rules["max_daily_hours"] = 6

    result = solve(problem, SolveOptions(seed=42, time_limit_sec=20, restarts=1, pattern_variants=1, use_sa=True))
    assert verify_summary(problem, result.schedule)["hard_violations"] == 0
    placed = Counter()
    for p in result.schedule.placements:
        placed[p.offering_id] += p.duration
    assert placed == {o.offering_id: hours[o.course_id] for o in problem.offerings}


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for the Studio contract test")
def test_python_converter_enforces_the_same_rules_as_the_studio(tmp_path):
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw["rooms"][0]["unavailable"] = [{"day": "Mon", "slots": [0], "reason": "Closed"}]
    path = tmp_path / "dataset.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    converted, studio = convert(raw), compile_in_studio(path)
    for rule in ("hard_4day", "hard_teacher_weekly_cap", "hard_teacher_daily_cap", "max_daily_hours",
                 "max_section_daily_slots", "hard_distinct_course_days", "max_days_per_section",
                 "min_days_per_section"):
        assert converted.rules[rule] == studio.rules[rule], rule
    assert EngineContext(converted).domains == EngineContext(studio).domains
