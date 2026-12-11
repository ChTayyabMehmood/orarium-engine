"""Command-line success and failure codes are scriptable."""

import subprocess
import sys
from pathlib import Path

from orarium_engine.models import Schedule
from orarium_engine.search import SolveOptions, solve

from .factories import make_problem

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