"""Command-line success and failure codes are scriptable."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from orarium_engine import cli
from orarium_engine.models import Placement, Schedule
from orarium_engine.search import SolveOptions, solve

from .factories import make_problem
from .test_parity import make_problem as make_small_problem

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "orarium_engine", *args],
                          check=False, cwd=ROOT, capture_output=True, text=True, timeout=60)


def test_verify_returns_nonzero_for_a_broken_schedule(tmp_path):
    problem = make_problem()
    problem_path, schedule_path = tmp_path / "problem.json", tmp_path / "schedule.json"
    problem.save(problem_path)
    Schedule(problem.problem_id, []).save(schedule_path)
    result = run_cli("verify", "--problem", str(problem_path), "--schedule", str(schedule_path))
    assert result.returncode == 1
    assert "hard_violations" in result.stdout


def test_verify_returns_zero_for_a_verified_schedule(tmp_path):
    problem = make_problem()
    solution = solve(problem, SolveOptions(seed=4, time_limit_sec=3, restarts=1,
                                           pattern_variants=1))
    assert solution.report["verification"]["hard_violations"] == 0
    problem_path, schedule_path = tmp_path / "problem.json", tmp_path / "schedule.json"
    problem.save(problem_path)
    solution.schedule.save(schedule_path)
    result = run_cli("verify", "--problem", str(problem_path), "--schedule", str(schedule_path))
    assert result.returncode == 0


def _export_args(tmp_path, problem, schedule):
    problem_path = tmp_path / "problem.json"
    schedule_path = tmp_path / "schedule.json"
    problem.save(problem_path)
    schedule.save(schedule_path)
    return SimpleNamespace(problem=str(problem_path), schedule=str(schedule_path),
                           outdir=str(tmp_path / "export"))


def test_export_refuses_a_schedule_with_hard_violations(tmp_path):
    problem = make_small_problem()
    args = _export_args(tmp_path, problem, Schedule(problem.problem_id, []))
    with pytest.raises(SystemExit) as stopped:
        cli.cmd_export(args)
    assert stopped.value.code == 1
    assert not (tmp_path / "export").exists()


def test_export_writes_a_verified_schedule(tmp_path):
    problem = make_small_problem()
    schedule = Schedule(problem.problem_id, [Placement("O1", 0, "Tue", 0, [0], "R1", 1)])
    args = _export_args(tmp_path, problem, schedule)
    cli.cmd_export(args)
    assert (tmp_path / "export" / "BSCS-5A.csv").exists()
    assert (tmp_path / "export" / "section_grids.json").exists()
