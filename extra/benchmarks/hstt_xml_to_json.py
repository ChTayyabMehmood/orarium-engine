"""Convert an ITC-style High School Timetabling XML instance to canonical Orarium JSON.

The converter maps the subset of the HSTT format that the engine understands:

* times          -> 5 days x 8 slots time grid
* Class resources -> sections
* Teacher resources -> teachers (with unavailable windows from constraints)
* Room resources  -> lecture rooms (features from resource groups)
* Events          -> offerings with one block of the event duration
* fixed <Time>    -> Offering.fixed_time (honoured by domain construction)

Multi-teacher and multi-room events are reduced to their first teacher/room;
this is documented as a known simplification of the adapter.
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from orarium_engine.models import (
    DEFAULT_RULES,
    Course,
    Offering,
    Problem,
    Room,
    Section,
    SlotWindow,
    Teacher,
    TimeGrid,
)

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def _load_instance(source: str) -> ET.Element:
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=60) as response:
            root = ET.fromstring(response.read())
    else:
        root = ET.parse(source).getroot()
    instance = root.find(".//Instance")
    if instance is None:
        raise ValueError("no <Instance> element found")
    return instance


def _refs(node: ET.Element | None, tag: str) -> list[str]:
    if node is None:
        return []
    return [child.attrib["Reference"] for child in node.findall(tag)]


def import_hstt_xml(source: str) -> Problem:
    instance = _load_instance(source)

    # ---- times -----------------------------------------------------------
    time_index: dict[str, tuple[str, int]] = {}
    for time in instance.find("Times").findall("Time"):
        day_ref = time.find("Day").attrib["Reference"]
        day_index = int(day_ref.rsplit("_", 1)[1]) - 1
        slot = int(time.findtext("Name").strip()[-1]) - 1
        time_index[time.attrib["Id"]] = (DAYS[day_index], slot)
    slots = [
        {"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{8 + i:02d}:55"}
        for i in range(8)
    ]

    # ---- resources --------------------------------------------------------
    resource_type: dict[str, str] = {}
    resource_groups: dict[str, list[str]] = {}
    for resource in instance.find("Resources").findall("Resource"):
        rid = resource.attrib["Id"]
        rtype = resource.find("ResourceType")
        resource_type[rid] = rtype.attrib["Reference"] if rtype is not None else "?"
        resource_groups[rid] = _refs(resource.find("ResourceGroups"), "ResourceGroup")

    unavailable: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    caps: dict[str, int] = {}
    splittable: set[str] = set()
    for constraint in instance.find("Constraints"):
        if constraint.tag == "SplitEventsConstraint":
            splittable.update(ref.attrib["Reference"]
                              for ref in constraint.findall("AppliesTo/Events/Event"))
        if constraint.tag == "AvoidUnavailableTimesConstraint":
            applies = [ref.attrib["Reference"]
                       for ref in constraint.findall("AppliesTo/Resources/Resource")]
            times = _refs(constraint.find("Times"), "Time")
            for rid in applies:
                for tid in times:
                    if tid in time_index:
                        day, slot = time_index[tid]
                        unavailable[rid][day].append(slot)
        elif constraint.tag == "LimitWorkloadConstraint":
            applies = [ref.attrib["Reference"]
                       for ref in constraint.findall("AppliesTo/Resources/Resource")]
            maximum = constraint.findtext("Maximum")
            if maximum is not None:
                for rid in applies:
                    caps[rid] = int(maximum)

    def windows(rid: str) -> list[SlotWindow]:
        return [SlotWindow(day, sorted(set(slots)), "benchmark unavailability")
                for day, slots in unavailable.get(rid, {}).items()]

    rooms = [
        Room(
            room_id=rid, name=rid, type="lecture", category="standard",
            capacity=1,  # capacities are not present in the benchmark XML
            features=[g.removeprefix("Room_") for g in groups
                      if g.startswith("Room_") and g != "Room_All"],
            unavailable=windows(rid),
        )
        for rid, groups in resource_groups.items()
        if resource_type.get(rid) == "Room"
    ]
    teachers = [
        Teacher(
            teacher_id=rid, name=rid, role="PFM",
            max_weekly_hours=1000, max_daily_hours=8,
            unavailable=windows(rid),
        )
        for rid in resource_types(resource_type, "Teacher")
    ]

    sections: list[Section] = []
    for rid in resource_types(resource_type, "Class"):
        semester = next(
            (int(g.replace("Class_Yr", "")) for g in resource_groups.get(rid, [])
             if g.startswith("Class_Yr") and g[8:].isdigit()),
            1,
        )
        sections.append(Section(rid, "HS", semester, rid, 1, 5))

    # ---- events -> courses and offerings ---------------------------------
    courses: list[Course] = []
    offerings: list[Offering] = []
    workload: dict[str, int] = defaultdict(int)
    synthetic_count = 0
    for event in instance.find("Events").findall("Event"):
        eid = event.attrib["Id"]
        duration = int(event.findtext("Duration"))
        time = event.find("Time")
        has_fixed_time = time is not None and time.attrib.get("Reference") in time_index
        # The benchmark permits long events to be split over several days.
        # Represent that as several blocks of at most two slots.
        if (eid in splittable or duration >= 6) and duration >= 4 and not has_fixed_time:
            pattern = [min(2, duration - offset) for offset in range(0, duration, 2)]
        else:
            pattern = [duration]
        course_ref = event.find("Course").attrib["Reference"] if event.find("Course") is not None else eid
        classes: list[str] = []
        teacher_ids: list[str] = []
        room_ids: list[str] = []
        for resource in event.find("Resources").findall("Resource"):
            rid = resource.attrib.get("Reference")
            rtype = resource.find("ResourceType")
            kind = resource_type.get(rid) if rid else (rtype.attrib["Reference"] if rtype is not None else "?")
            if kind == "Class" and rid:
                classes.append(rid)
            elif kind == "Teacher" and rid:
                teacher_ids.append(rid)
            elif kind == "Room" and rid:
                room_ids.append(rid)

        if not classes:
            synthetic_count += 1
            sid = f"SYN-{synthetic_count:03d}"
            sections.append(Section(sid, "HS", 0, sid, 1, 5))
            classes = [sid]
        if not teacher_ids:
            synthetic_count += 1
            tid = f"SYNT-{synthetic_count:03d}"
            teachers.append(Teacher(tid, tid, max_weekly_hours=1000, max_daily_hours=8))
            teacher_ids = [tid]

        courses.append(Course(
            course_id=eid, code=course_ref, title=event.findtext("Name") or eid,
            credit_hours=duration, course_type="theory", block_pattern=pattern,
            required_room_type="lecture" if room_ids else "none",
            required_room_ids=room_ids, mode="physical" if room_ids else "online",
        ))
        fixed: list = []
        if has_fixed_time:
            day, slot = time_index[time.attrib["Reference"]]
            fixed = [day, slot]
        offerings.append(Offering(
            offering_id=f"OFF-{eid}", course_id=eid, section_ids=classes,
            teacher_id=teacher_ids[0], block_pattern=pattern, fixed_time=fixed,
        ))
        workload[teacher_ids[0]] += duration

    for teacher in teachers:
        teacher.max_weekly_hours = max(caps.get(teacher.teacher_id, 0),
                                       workload.get(teacher.teacher_id, 0), 1)

    rules = dict(DEFAULT_RULES)
    rules["hard_4day"] = False
    rules["max_days_per_section"] = 5
    rules["gap_target_slots"] = 1

    grid = TimeGrid(days=list(DAYS), slots=slots, lab_windows=[], blocked=[])
    return Problem(
        problem_id=instance.findtext("MetaData/Name") or instance.attrib.get("Id", "hstt"),
        time_grid=grid, rooms=rooms, teachers=teachers, sections=sections,
        courses=courses, offerings=offerings, rules=rules,
        source={"format": "hstt-xml", "instance": instance.attrib.get("Id", "")},
    )


def resource_types(resource_type: dict[str, str], kind: str) -> list[str]:
    return [rid for rid, value in resource_type.items() if value == kind]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="XML file path or URL")
    parser.add_argument("--out", required=True, help="output canonical Problem JSON")
    args = parser.parse_args()
    problem = import_hstt_xml(args.source)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    problem.save(out)
    print(f"Converted {problem.problem_id}: {len(problem.sections)} sections, "
          f"{len(problem.teachers)} teachers, {len(problem.rooms)} rooms, "
          f"{len(problem.courses)} courses, {len(problem.offerings)} offerings -> {out}")


if __name__ == "__main__":
    main()
