"""Tests for the CCP dataset adapter."""

from __future__ import annotations

import json
from pathlib import Path

from examples.ccp_dataset_to_problem import convert
from orarium_engine.context import EngineContext

DATASET = Path(__file__).resolve().parents[1] / "dataset" / "dataset_1_constraints.json"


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
