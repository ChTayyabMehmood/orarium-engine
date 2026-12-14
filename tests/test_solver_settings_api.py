"""Settings endpoint: engine toggles, profiles and mode-aware solve requests."""

import pytest

from orarium_engine import cpsat
from orarium_engine.studio_server import solver_config

from .test_parity import make_problem
from .test_studio_server import post

no_cpsat = pytest.mark.skipif(not cpsat.available(), reason="ortools extra not installed")


def get(server, path):
    import http.client
    import json

    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    connection.request("GET", path)
    response = connection.getresponse()
    payload = json.loads(response.read())
    connection.close()
    return response.status, payload


def test_settings_endpoint_reports_modes_capabilities_and_availability(server):
    status, settings = get(server, "/api/settings")
    assert status == 200
    assert settings["mode"] in ("hybrid", "cpsat", "custom")
    assert settings["modeLabel"]
    assert settings["modeReady"] is settings["ortools"]
    assert {item["key"] for item in settings["modes"]} == {"hybrid", "cpsat", "custom"}
    assert settings["capabilities"]["unsupported"] == []
    status, health = get(server, "/api/health")
    assert health["settings"]["mode"] == settings["mode"]
    assert health["profile"] == settings["profile"]


def test_settings_rejects_switching_both_engines_off(server):
    before = get(server, "/api/settings")[1]
    status, result = post(server, {"settings": {"cpsatEnabled": False, "customEnabled": False}},
                          path="/api/settings")
    assert status == 400
    assert "at least one scheduling engine" in result["error"].lower()
    after = get(server, "/api/settings")[1]
    assert after["cpsatEnabled"] == before["cpsatEnabled"]
    assert after["customEnabled"] == before["customEnabled"]


def test_settings_save_custom_only_and_restart_persistence(server):
    status, saved = post(server, {"settings": {"cpsatEnabled": False, "customEnabled": True}},
                         path="/api/settings")
    assert status == 200
    assert saved["mode"] == "custom"
    status, reloaded = get(server, "/api/settings")
    assert reloaded["mode"] == "custom"
    # The active mode travels with each solve request.
    problem = make_problem()
    status, result = post(server, {"schema": "orarium.solve.request.v1",
                                   "problem": problem.to_dict(),
                                   "options": {"timeLimitSec": 4, "seed": 0}})
    assert status == 200, result
    assert result["report"]["mode"] == "custom"
    assert result["report"]["status"] == "verified_feasible"


def test_settings_reject_cp_sat_only_when_or_tools_is_missing(server, monkeypatch):
    import orarium_engine.studio_server as server_module
    monkeypatch.setattr(server_module.cpsat, "available", lambda: False)
    status, result = post(server, {"settings": {"cpsatEnabled": True, "customEnabled": False}},
                          path="/api/settings")
    assert status == 422
    assert result["status"] == "solver_unavailable"


def test_solve_request_rejects_an_unknown_mode(server):
    problem = make_problem()
    status, result = post(server, {"schema": "orarium.solve.request.v1",
                                   "problem": problem.to_dict(),
                                   "options": {"timeLimitSec": 4, "seed": 0, "mode": "nope"}})
    assert status == 400
    assert "Unknown scheduling mode" in result["error"]


def test_solve_request_reports_solver_unavailable_without_or_tools(server, monkeypatch):
    import orarium_engine.studio_server as server_module
    monkeypatch.setattr(server_module.cpsat, "available", lambda: False)
    problem = make_problem()
    status, result = post(server, {"schema": "orarium.solve.request.v1",
                                   "problem": problem.to_dict(),
                                   "options": {"timeLimitSec": 4, "seed": 0, "mode": "cpsat"}})
    assert status == 422
    assert result["status"] == "solver_unavailable"


def test_cloud_profile_caps_the_requested_budget(server, monkeypatch):
    seen = []
    original = solver_config.effective_time_limit

    def spy(settings, requested, profile=None):
        capped = original(settings, requested, profile)
        seen.append((requested, profile, capped))
        return capped

    monkeypatch.setattr(solver_config, "effective_time_limit", spy)
    # The problem is left out on purpose: the budget is applied while parsing
    # the options, and the request fails before any solve can start.
    status, _result = post(server, {"schema": "orarium.solve.request.v1",
                                    "options": {"timeLimitSec": 300, "seed": 0,
                                                "profile": "cloud"}})
    assert status == 400
    assert seen and seen[0][0] == 300.0 and seen[0][1] == "cloud" and seen[0][2] == 60.0


@no_cpsat
def test_cp_sat_only_mode_runs_through_the_endpoint(server):
    problem = make_problem()
    status, result = post(server, {"schema": "orarium.solve.request.v1",
                                   "problem": problem.to_dict(),
                                   "options": {"timeLimitSec": 4, "seed": 0, "mode": "cpsat"}})
    assert status == 200, result
    assert result["report"]["mode"] == "cpsat"
    assert result["report"]["status"] == "verified_feasible"
    assert result["report"]["solver_status"] in ("optimal", "feasible")
    assert result["schedule"]["solver"]["stats"]["cpsat"]["hard"] == 0


def test_regenerate_request_reports_mode_and_preserves_protected_sessions(server):
    from .factories import make_problem as full_problem
    problem = full_problem()
    status, solved = post(server, {"schema": "orarium.solve.request.v1",
                                   "problem": problem.to_dict(),
                                   "options": {"timeLimitSec": 4, "seed": 0, "mode": "custom"}})
    assert status == 200, solved
    schedule = solved["schedule"]
    assert len(schedule["placements"]) > 1
    kept = schedule["placements"][1]
    status, result = post(server, {"schema": "orarium.regenerate.request.v1",
                                   "problem": problem.to_dict(), "schedule": schedule,
                                   "selected": [[schedule["placements"][0]["offering_id"], 0]],
                                   "locked": [],
                                   "options": {"timeLimitSec": 4, "seed": 0, "mode": "custom"}},
                                  path="/api/regenerate")
    assert status == 200, result
    assert result["report"]["mode"] == "custom"
    assert result["report"]["verification"]["hard_violations"] == 0
    moved = next(p for p in result["schedule"]["placements"]
                 if p["offering_id"] == kept["offering_id"] and p["block_index"] == kept["block_index"])
    assert (moved["day"], moved["start_slot"], moved["room_id"]) == (
        kept["day"], kept["start_slot"], kept["room_id"])
