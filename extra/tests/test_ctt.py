"""Tests for the ITC-2007 .ctt adapter."""

from __future__ import annotations

from extra.benchmarks.ctt_to_json import import_ctt

CTT = """Name: TestInstance
Courses: 2
Rooms: 2
Days: 5
Periods_per_day: 4
Curricula: 1
Constraints: 1

COURSES:
c1 t1 2 2 30
c2 t2 2 2 30

ROOMS:
A 50
B 50

CURRICULA:
q1 2 c1 c2

UNAVAILABILITY_CONSTRAINTS:
c1 0 0

END.
"""


def test_ctt_conversion(tmp_path):
    path = tmp_path / "test.ctt"
    path.write_text(CTT, encoding="utf-8")
    problem = import_ctt(str(path))

    assert problem.problem_id == "TestInstance"
    assert len(problem.time_grid.slots) == 4
    assert [r.room_id for r in problem.rooms] == ["A", "B"]
    assert [s.section_id for s in problem.sections] == ["q1"]
    assert {t.teacher_id for t in problem.teachers} == {"t1", "t2"}

    course = problem.course_map["c1"]
    assert course.block_pattern == [1, 1]
    assert any(w.day == "Mon" and w.slots == [0] for w in course.unavailable_slots)
    assert problem.offerings[0].section_ids == ["q1"]

    out = tmp_path / "problem.json"
    problem.save(out)
    assert out.exists()
