"""Tests for the HSTT XML -> canonical JSON converter."""

from __future__ import annotations

from pathlib import Path

from extra.benchmarks.hstt_xml_to_json import import_hstt_xml

XML = """<HighSchoolTimetableArchive><Instances><Instance Id="T">
  <MetaData><Name>TEST-HSTT</Name></MetaData>
  <Times>
    <Time Id="Mon1"><Name>Mon1</Name><Day Reference="Day_1"/></Time>
    <Time Id="Tue1"><Name>Tue1</Name><Day Reference="Day_2"/></Time>
  </Times>
  <Resources>
    <ResourceTypes><ResourceType Id="Room"/><ResourceType Id="Teacher"/><ResourceType Id="Class"/></ResourceTypes>
    <ResourceGroups><ResourceGroup Id="Room_All"/><ResourceGroup Id="Class_All"/></ResourceGroups>
    <Resource Id="r1"><ResourceType Reference="Room"/><ResourceGroups><ResourceGroup Reference="Room_All"/></ResourceGroups></Resource>
    <Resource Id="t1"><ResourceType Reference="Teacher"/></Resource>
    <Resource Id="c1"><ResourceType Reference="Class"/><ResourceGroups><ResourceGroup Reference="Class_All"/></ResourceGroups></Resource>
  </Resources>
  <Events>
    <Event Id="E1"><Name>Event 1</Name><Duration>4</Duration><Course Reference="C1"/>
      <Resources><Resource Reference="c1"/><Resource Reference="t1"/><Resource Reference="r1"/></Resources>
    </Event>
    <Event Id="E2"><Name>Event 2</Name><Duration>2</Duration><Course Reference="C2"/>
      <Time Reference="Tue1"/>
      <Resources><Resource Reference="c1"/><Resource Reference="t1"/></Resources>
    </Event>
  </Events>
  <Constraints>
    <SplitEventsConstraint><AppliesTo><Events><Event Reference="E1"/></Events></AppliesTo></SplitEventsConstraint>
    <AvoidUnavailableTimesConstraint>
      <AppliesTo><Resources><Resource Reference="t1"/></Resources></AppliesTo>
      <Times><Time Reference="Mon1"/></Times>
    </AvoidUnavailableTimesConstraint>
  </Constraints>
</Instance></Instances></HighSchoolTimetableArchive>
"""


def test_converter_maps_core_entities(tmp_path):
    path = tmp_path / "instance.xml"
    path.write_text(XML, encoding="utf-8")
    problem = import_hstt_xml(str(path))

    assert problem.problem_id == "TEST-HSTT"
    assert len(problem.time_grid.days) == 5
    assert len(problem.time_grid.slots) == 8
    assert [r.room_id for r in problem.rooms] == ["r1"]
    assert {t.teacher_id for t in problem.teachers} == {"t1"}
    assert {s.section_id for s in problem.sections} == {"c1"}

    split = next(o for o in problem.offerings if o.offering_id == "OFF-E1")
    assert split.block_pattern == [2, 2]
    fixed = next(o for o in problem.offerings if o.offering_id == "OFF-E2")
    assert fixed.fixed_time == ["Tue", 0]

    teacher = problem.teacher_map["t1"]
    assert any(w.day == "Mon" and w.slots == [0] for w in teacher.unavailable)

    out = tmp_path / "problem.json"
    problem.save(out)
    assert Path(out).exists()
