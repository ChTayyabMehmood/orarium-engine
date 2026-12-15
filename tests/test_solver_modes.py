"""Scheduling-engine modes: selection, persistence, CP-SAT-only, custom-only.

Configuration and custom-only behaviour are checked without OR-Tools; the
CP-SAT-only cases skip when the optional extra is absent.
"""

import pytest

from orarium_engine import cpsat, solver_config
from orarium_engine.diagnostics import (
    PROVEN_INFEASIBLE,
    SOLVER_UNAVAILABLE,
    SolveFailure,
)
from orarium_engine.search import SolveOptions, solve
from orarium_engine.verifier import verify_summary

from .factories import make_problem

FAST = {"time_limit_sec": 4.0, "seed": 0}
no_cpsat = pytest.mark.skipif(not cpsat.available(), reason="ortools extra not installed")


def test_mode_mapping_from_the_two_toggles():
    assert solver_config.mode_for(True, True) == solver_config.HYBRID
    assert solver_config.mode_for(True, False) == solver_config.CPSAT
    assert solver_config.mode_for(False, True) == solver_config.CUSTOM
    with pytest.raises(solver_config.SolverConfigurationError):
        solver_config.mode_for(False, False)


def test_normalized_settings_are_stable_across_load_and_save(tmp_path, monkeypatch):
    monkeypatch.setenv("ORARIUM_DATA_DIR", str(tmp_path))
    saved = solver_config.save_settings({"cpsatEnabled": False, "customEnabled": True,
                                         "profile": "cloud", "workers": 8})
    assert saved["mode"] == solver_config.CUSTOM
    assert saved["profile"] == solver_config.CLOUD
    assert saved["workers"] == 1  # cloud keeps one CP-SAT worker
    reloaded = solver_config.load_settings()
    assert reloaded["mode"] == solver_config.CUSTOM
    assert reloaded["modeLabel"] == solver_config.MODE_LABELS[solver_config.CUSTOM]
    assert reloaded["workers"] == 1


def test_legacy_speed_only_settings_stay_hybrid():
    settings = solver_config.normalize_settings({"speed": "quick", "seed": 7})
    assert settings["mode"] == solver_config.HYBRID
    assert settings["cpsatEnabled"] and settings["customEnabled"]
    assert settings["seed"] == 7


def test_public_settings_report_capabilities_and_warnings():
    hybrid = solver_config.public_settings(ortools_available=True)
    assert hybrid["modeReady"] is True
    assert hybrid["ortools"] is True
    assert hybrid["warning"] is None
    assert {item["key"] for item in hybrid["modes"]} == set(solver_config.MODES)
    coverage = hybrid["capabilities"]
    assert coverage["unsupported"] == []
    assert any(item["key"] == "student_gaps" for item in coverage["soft"])
    assert any(item["key"] == "teacher_conflict" for item in coverage["hard"])
    without = solver_config.public_settings(ortools_available=False)
    assert without["modeReady"] is False
    assert "OR-Tools" in without["warning"]


def test_cloud_profile_caps_the_time_budget_and_workers():
    settings = solver_config.normalize_settings({"profile": "cloud", "timeBudgetSec": 60})
    assert solver_config.effective_time_limit(settings, 300) == 60
    assert solver_config.effective_time_limit(settings, 10) == 10
    assert solver_config.effective_workers(settings) == 1
    controls = solver_config.run_controls(settings, profile="cloud")
    assert controls["workers"] == 1 and controls["polish"] is False
    local = solver_config.run_controls(solver_config.normalize_settings({}), profile="local")
    assert local["polish"] is True


def test_production_defaults_to_the_cloud_profile_and_activates_the_margin(monkeypatch):
    monkeypatch.setenv("ORARIUM_ENVIRONMENT", "production")
    monkeypatch.delenv("ORARIUM_DEFAULT_PROFILE", raising=False)
    assert solver_config.normalize_settings({})["profile"] == solver_config.CLOUD
    assert solver_config.function_limit_active() is True
    assert solver_config.platform_seconds() == 300.0
    monkeypatch.delenv("ORARIUM_ENVIRONMENT")
    monkeypatch.delenv("ORARIUM_MAX_FUNCTION_SECONDS", raising=False)
    assert solver_config.normalize_settings({})["profile"] == solver_config.LOCAL
    assert solver_config.function_limit_active() is False


def test_custom_only_never_calls_cpsat_even_when_installed(monkeypatch):
    problem = make_problem()
    calls = []

    def explode(*_args, **_kwargs):
        calls.append("cpsat")
        raise AssertionError("CP-SAT must not run in custom-only mode")

    class Guard:
        FEASIBLE = "feasible"
        OPTIMAL = "optimal"
        INFEASIBLE = "infeasible"
        UNKNOWN = "unknown"

        @staticmethod
        def available():
            return True

        @staticmethod
        def applicable(_problem):
            return True

        solve_optimized = staticmethod(explode)
        solve_max_coverage = staticmethod(explode)
        solve_feasibility = staticmethod(explode)

    monkeypatch.setattr("orarium_engine.search.cpsat", Guard)
    result = solve(problem, SolveOptions(mode="custom", **FAST))
    assert result.report["mode"] == "custom"
    assert result.report["status"] == "verified_feasible"
    assert calls == []


def test_custom_only_works_without_ortools(monkeypatch):
    problem = make_problem()
    monkeypatch.setattr("orarium_engine.search.cpsat", None)
    result = solve(problem, SolveOptions(mode="custom", **FAST))
    assert result.report["mode"] == "custom"
    assert result.report["status"] == "verified_feasible"
    assert verify_summary(problem, result.schedule)["hard_violations"] == 0


@no_cpsat
def test_cpsat_only_mode_uses_only_cpsat():
    problem = make_problem()
    result = solve(problem, SolveOptions(mode="cpsat", **FAST))
    assert result.report["mode"] == "cpsat"
    assert result.report["solver_status"] in ("optimal", "feasible")
    assert result.report["status"] == "verified_feasible"
    assert verify_summary(problem, result.schedule)["hard_violations"] == 0
    stats = result.schedule.solver["stats"]
    assert stats["cpsat"]["hard"] == 0
    assert stats["cpsat"]["modelled_terms"]
    assert "s6_teacher_balance" in stats["cpsat"]["unmodelled_terms"]
    assert not any("attempt" in entry for entry in result.report["attempts"])


@no_cpsat
def test_cpsat_only_keeps_locked_placements():
    problem = make_problem()
    seed_result = solve(problem, SolveOptions(mode="custom", **FAST))
    locked = seed_result.schedule.placements[0]
    locked_key = (locked.offering_id, locked.block_index)
    result = solve(problem, SolveOptions(mode="cpsat", locked={locked_key: locked}, **FAST))
    placements = {(p.offering_id, p.block_index): p for p in result.schedule.placements}
    assert placements[locked_key] == locked


def test_cpsat_only_without_ortools_reports_solver_unavailable(monkeypatch):
    problem = make_problem()
    monkeypatch.setattr("orarium_engine.search.cpsat", None)
    with pytest.raises(SolveFailure) as failure:
        solve(problem, SolveOptions(mode="cpsat", **FAST))
    assert failure.value.status == SOLVER_UNAVAILABLE
    assert "OR-Tools" in str(failure.value)


@no_cpsat
def test_cpsat_only_proven_infeasible_without_search():
    problem = make_problem()
    problem.sections[0].student_count = 500
    with pytest.raises(SolveFailure) as failure:
        solve(problem, SolveOptions(mode="cpsat", **FAST))
    assert failure.value.status == PROVEN_INFEASIBLE


@no_cpsat
def test_hybrid_mode_keeps_a_verified_incumbent():
    problem = make_problem()
    result = solve(problem, SolveOptions(mode="hybrid", **FAST))
    assert result.report["mode"] == "hybrid"
    assert result.report["status"] == "verified_feasible"
    assert verify_summary(problem, result.schedule)["hard_violations"] == 0


@no_cpsat
def test_cross_mode_hard_constraints_agree():
    problem = make_problem()
    for mode in ("custom", "cpsat", "hybrid"):
        result = solve(problem, SolveOptions(mode=mode, **FAST))
        assert verify_summary(problem, result.schedule)["hard_violations"] == 0, mode
        assert result.report["mode"] == mode


def test_custom_only_draft_is_conflict_free_and_marked_partial():
    from orarium_engine.verifier import verify_partial

    from .test_cpsat import _pigeonhole_problem
    result = solve(_pigeonhole_problem(),
                   SolveOptions(mode="custom", seed=3, time_limit_sec=4.0,
                                restarts=1, pattern_variants=1))
    report = result.report
    assert report["status"] == "partial_draft"
    assert report["solver_status"] in ("partial_draft", "proven_infeasible")
    assert verify_partial(result.problem, result.schedule)["conflict_violations"] == 0


@no_cpsat
def test_cpsat_only_draft_is_conflict_free_and_marked_proven_infeasible(monkeypatch):
    from orarium_engine import search as search_module
    from orarium_engine.verifier import verify_partial

    from .test_cpsat import _pigeonhole_problem
    # Bypass the pre-flight necessary conditions so the CP-SAT proof path
    # decides, as it does for problems the proofs cannot catch.
    monkeypatch.setattr(search_module, "proofs", lambda _ctx: [])
    result = solve(_pigeonhole_problem(), SolveOptions(mode="cpsat", seed=1, time_limit_sec=4.0))
    report = result.report
    assert report["status"] == "partial_draft"
    assert report["solver_status"] == "proven_infeasible"
    assert report["proven_infeasible"] is True
    assert report["mode"] == "cpsat"
    assert verify_partial(result.problem, result.schedule)["conflict_violations"] == 0


@no_cpsat
def test_repair_uses_cpsat_and_protects_out_of_scope_sessions():
    from orarium_engine.regeneration import regenerate

    from .test_regeneration import example
    problem, schedule = example()
    protected_before = schedule.placements[1]
    options = SolveOptions(mode="cpsat", time_limit_sec=3.0, seed=0)
    updated, report = regenerate(problem, schedule, {("O1", 0)}, set(), options)
    assert report["verification"]["hard_violations"] == 0
    assert report["mode"] == "cpsat"
    assert "cpsat" in report
    placements = {(p.offering_id, p.block_index): p for p in updated.placements}
    assert placements[("O2", 0)] == protected_before
    assert report["changed"] <= 1


@no_cpsat
def test_cpsat_objective_equals_the_engine_score_for_modelled_terms():
    from orarium_engine.context import EngineContext
    problem = make_problem()
    ctx = EngineContext(problem)
    result = cpsat.solve_optimized(ctx, 8.0, seed=1, worker_count=1)
    assert result.placements is not None
    evaluation = ctx.evaluate(result.placements)
    expected = sum(value for name, value in evaluation.components.items()
                   if name != "s6_teacher_balance")
    assert result.objective == expected
    assert "s6_teacher_balance" in result.unmodelled


@no_cpsat
def test_cpsat_only_first_valid_returns_a_verified_solution():
    problem = make_problem()
    result = solve(problem, SolveOptions(mode="cpsat", seed=0, time_limit_sec=4.0,
                                         first_valid=True))
    assert result.report["status"] == "verified_feasible"
    assert result.report["solver_status"] in ("feasible", "optimal")
    assert verify_summary(problem, result.schedule)["hard_violations"] == 0


def test_backup_carries_and_restores_the_engine_settings(tmp_path, monkeypatch):
    from orarium_engine import history

    monkeypatch.setenv("ORARIUM_DATA_DIR", str(tmp_path))
    solver_config.save_settings({"cpsatEnabled": False, "customEnabled": True,
                                 "profile": "cloud", "timeBudgetSec": 45})
    backup = history.export_backup()
    assert backup["settings"]["mode"] == solver_config.CUSTOM
    assert backup["settings"]["timeBudgetSec"] == 45
    solver_config.save_settings({"cpsatEnabled": True, "customEnabled": True})
    restored = history.import_backup({"schema": history.BACKUP_SCHEMA,
                                      "settings": backup["settings"], "versions": []})
    assert restored == {"added": 0, "skipped": 0}
    assert solver_config.load_settings()["mode"] == solver_config.CUSTOM
    with pytest.raises(ValueError):
        history.import_backup({"schema": history.BACKUP_SCHEMA,
                               "settings": {"cpsatEnabled": False, "customEnabled": False},
                               "versions": []})
