"""Tests for the CCP dataset adapter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from extra.adapters.ccp_dataset_to_problem import convert
from orarium_engine.context import EngineContext

DATASET = Path(__file__).resolve().parents[2] / "datasets" / "legacy-dataset-1-constraints.json"


def test_ccp_dataset_converts_to_canonical_problem():
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    problem = convert(data)
    assert len(problem.sections) == 18
    assert len(problem.courses) == 105
    assert len(problem.teachers) == 40
    assert len(problem.rooms) == 14
    assert sum(r.type == "lab" for r in problem.rooms) == 5

    ctx = EngineContext(problem)
    assert ctx.precheck()["blocks"] == 165
    assert ctx.precheck()["empty_domains"] == {}


def test_invalid_allocation_is_reported_and_attendance_preserved():
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    data["offerings"][0]["student_count"] = 17
    assert convert(data).offerings[0].student_count == 17
    data["offerings"][0]["section_id"] = "missing"
    with pytest.raises(ValueError, match="unknown sections"):
        convert(data)
