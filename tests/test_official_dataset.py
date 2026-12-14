"""The converted official workbook and its before/after evidence stay valid."""

import json
from pathlib import Path

from orarium_engine.models import Placement, Schedule
from orarium_engine.studio_dataset import convert
from orarium_engine.validation import validate_problem
from orarium_engine.verifier import verify_summary

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / "datasets" / "official"


def load(name):
    return json.loads((OFFICIAL / name).read_text(encoding="utf-8"))


def test_converted_official_dataset_is_valid_and_the_original_verifies():
    dataset = load("bs-cs-it-fall-2026.json")
    original = load("bs-cs-it-fall-2026-original.json")
    assert len(dataset["sections"]) == 23
    assert len(dataset["assignments"]) == 182
    assert sum(a.get("studentCount", 0) for a in dataset["assignments"]) == 50 * 182
    assert sum(t["role"] == "visiting" for t in dataset["teachers"]) == 35
    assert all(t["soft"].get("preferredSlots") for t in dataset["teachers"]
               if t["role"] == "visiting")

    problem = convert(dataset)
    assert validate_problem(problem) == []
    schedule = Schedule(problem.problem_id, [
        Placement(item["offeringId"], item["blockIndex"], item["day"], item["startSlot"],
                  item["slots"], item["roomId"], item["duration"])
        for item in original["sessions"]
    ])
    assert verify_summary(problem, schedule)["hard_violations"] == 0


def test_official_analysis_shows_the_gap_improvement_and_protected_visiting_teachers():
    report = load("bs-cs-it-fall-2026-analysis.json")
    original = report["original"]
    optimized = report["optimized"]
    assert original["hard_violations"] == 0
    assert optimized["hard_violations"] == 0
    assert optimized["total_gaps"] < original["total_gaps"]
    assert optimized["sections_over_target"] == 0
    assert optimized["visiting_wish_misses"] == 0
    assert optimized["visiting_classes_locked"] > 0
    assert optimized["moved_blocks"] > 0
    assert original["sections_over_target"] > 0


def test_lab_courses_keep_lab_requirement_and_mixed_use_rooms_are_explicit():
    dataset = load("bs-cs-it-fall-2026.json")
    labs = [c for c in dataset["courses"] if c["type"] == "lab"]
    assert labs and all(c["requiredRoomType"] == "lab" for c in labs)
    mixed = [r for r in dataset["rooms"]
             if r["type"] == "lab" and "theory" in r.get("features", [])]
    assert {r["name"] for r in mixed} == {"PL1", "SL2"}
    assert all(r["type"] == "lab" for r in dataset["rooms"]
               if "lab" in r["name"].lower() or r["name"] in {"PL1", "PL2", "SL1", "SL2"})
