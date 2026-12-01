"""Deterministic in-memory problem used by the dataset-free test suite."""

from __future__ import annotations

from orarium_engine.models import (
    Course,
    Offering,
    Problem,
    Room,
    Section,
    SlotWindow,
    Teacher,
    TimeGrid,
)


def make_problem() -> Problem:
    slots = [
        {"slot_id": i, "start": f"{8 + i // 2:02d}:00", "end": f"{8 + i // 2:02d}:55"}
        for i in range(9)
    ]
    grid = TimeGrid(
        days=["Mon", "Tue", "Wed", "Thu", "Fri"],
        slots=slots,
        lab_windows=[[0, 1, 2], [3, 4, 5], [6, 7, 8]],
        blocked=[SlotWindow("Fri", [5], "prayer"), SlotWindow("Wed", [7], "event")],
    )
    rooms = [
        Room("R1", "Lecture 1", "lecture", capacity=50),
        Room("R2", "Lecture 2", "lecture", capacity=50),
        Room("L1", "Lab", "lab", "computing", capacity=40, features=["computing"]),
    ]
    teachers = [
        Teacher("T1", "Dr. A", preferences={"avoid_slots": [8]}),
        Teacher("T2", "Dr. B"),
        Teacher("T3", "Dr. C"),
    ]
    sections = [Section(f"S{i}", "BSCS", 1, f"BSCS 1{i}", 30, 3) for i in (1, 2, 3)]
    courses = [
        Course("C1", "CS101", "Intro", 3, "theory", [2], "lecture"),
        Course("C2", "CS102", "Math", 3, "theory", [2], "lecture"),
        Course("C3", "CSL101", "Lab", 3, "lab", [3], "lab",
               required_features=["computing"], lab_category="computing"),
        Course("C4", "CS103", "Split", 3, "theory", [2, 1], "lecture"),
    ]
    offerings = []
    for i in (1, 2, 3):
        offerings += [
            Offering(f"C1-S{i}", "C1", [f"S{i}"], "T1", [2]),
            Offering(f"C2-S{i}", "C2", [f"S{i}"], "T2", [2]),
            Offering(f"C3-S{i}", "C3", [f"S{i}"], "T3", [3]),
        ]
    offerings.append(Offering("C4-S1", "C4", ["S1"], "T1", [2, 1]))
    return Problem("test-problem", grid, rooms, teachers, sections, courses, offerings)
