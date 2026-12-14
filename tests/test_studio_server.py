"""End-to-end tests for the local Studio-to-engine HTTP bridge."""

import http.client
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from .test_parity import make_problem


def post(server, body, headers=None, path="/api/solve"):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    data = json.dumps(body)
    connection.request("POST", path, data, {"Content-Type": "application/json", **(headers or {})})
    response = connection.getresponse()
    result = response.status, json.loads(response.read())
    connection.close()
    return result


def test_solver_endpoint_returns_verified_python_schedule(server):
    problem = make_problem()
    request = {"schema": "orarium.solve.request.v1", "problem": problem.to_dict(),
               "options": {"timeLimitSec": 1, "seed": 0}}
    status, result = post(server, request)
    assert status == 200
    assert result["report"]["status"] == "verified_feasible"
    assert result["schedule"]["solver"]["seed"] == 0
    assert len(result["schedule"]["placements"]) == 1


def test_selective_regeneration_endpoint(server):
    from orarium_engine.models import SlotWindow

    from .test_regeneration import example

    problem, schedule = example()
    problem.teachers[0].unavailable = [SlotWindow('Tue', [0])]
    status, result = post(server, {
        'schema': 'orarium.regenerate.request.v1', 'problem': problem.to_dict(),
        'schedule': schedule.to_dict(), 'selected': [['O1', 0]], 'locked': [],
        'options': {'timeLimitSec': 1},
    }, path='/api/regenerate')
    assert status == 200, result
    assert result['report']['verification']['hard_violations'] == 0
    assert result['schedule']['placements'][1] == schedule.placements[1].to_dict()


def test_diagnose_endpoint_explains_every_unresolved_block(server):
    problem = make_problem()
    schedule = {"problem_id": problem.problem_id, "placements": []}
    status, result = post(server, {
        "schema": "orarium.diagnose.request.v1", "problem": problem.to_dict(), "schedule": schedule,
    }, path="/api/diagnose")
    assert status == 200, result
    assert result["missing_blocks"] == 1
    [evidence] = result["unresolved"]
    assert evidence["offering"] == "O1"
    assert evidence["course"] == "C1"
    assert evidence["sections"] == ["BSCS-5A"]
    assert evidence["teacher"] == "T1"
    assert evidence["domain_size"] > 0
    assert evidence["rooms_eligible"] == ["R1"]
    assert evidence["actions"]


def test_diagnose_endpoint_is_clean_when_nothing_is_missing(server):
    from orarium_engine.models import Placement, Schedule
    problem = make_problem()
    schedule = Schedule(problem.problem_id, [Placement("O1", 0, "Tue", 0, [0], "R1", 1)])
    status, result = post(server, {
        "schema": "orarium.diagnose.request.v1", "problem": problem.to_dict(),
        "schedule": schedule.to_dict(),
    }, path="/api/diagnose")
    assert status == 200, result
    assert result["missing_blocks"] == 0
    assert result["unresolved"] == []
    assert result["proven_infeasible"] is False


def test_verify_endpoint_checks_the_entire_manual_edit(server):
    from .test_regeneration import example
    problem, schedule = example()
    schedule.placements[1].day = schedule.placements[0].day
    status, result = post(server, {'schema': 'orarium.verify.request.v1',
                                  'problem': problem.to_dict(), 'schedule': schedule.to_dict()},
                          path='/api/verify')
    assert status == 200
    assert result['verification']['hard_violations'] > 0
    assert 'TEACHER_OVERLAP' in result['verification']['by_type']


def test_rejects_cross_origin_and_bad_input(server):
    assert post(server, {}, {"Origin": "https://example.com"})[0] == 403
    assert post(server, {})[0] == 400


def test_versions_endpoint(server, tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path))
    status, data = post(server, {'name': 'Fall', 'snapshot': {'dataset': {'name': 'CS'}, 'schedule': None}},
                        path='/api/versions')
    assert status == 201
    connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
    connection.request('GET', f"/api/versions/{data['id']}")
    response = connection.getresponse()
    assert response.status == 200
    assert json.loads(response.read())['dataset']['name'] == 'CS'
    connection.close()


def test_infeasible_room_capacity_returns_explanation(server):
    problem = make_problem()
    problem.sections[0].student_count = 500
    request = {"schema": "orarium.solve.request.v1", "problem": problem.to_dict(),
               "options": {"timeLimitSec": 1}}
    status, result = post(server, request)
    assert status == 422
    assert "No complete starting schedule" in result["error"]


def test_server_does_not_serve_repository_files(server):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.request("GET", "/frontend/%2e%2e/pyproject.toml")
    assert connection.getresponse().status == 404
    connection.close()


def test_rejects_nonlocal_host_and_malformed_json_shape(server):
    assert post(server, [], {})[0] == 400
    assert post(server, {}, {"Host": "attacker.example"})[0] == 403
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.request("HEAD", "/README.md")
    assert connection.getresponse().status == 404
    connection.close()


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for the Studio contract test")
def test_actual_frontend_payload_round_trips_through_solver(server):
    root = Path(__file__).resolve().parents[1]
    script = """
      import { normalizeDataset } from './frontend/js/model.mjs';
      import { compileEngineProblem } from './frontend/js/engine.mjs';
      const data = normalizeDataset({
        meta: {name: 'Contract test'},
        timeGrid: {days: ['Mon','Tue','Wed'], slots: [0,1,2,3].map(i => ({id:i,start:`${8+i<10?'0':''}${8+i}:00`,end:`${9+i<10?'0':''}${9+i}:00`})), labWindows: [[0,1,2]], blocked: []},
        teachers: [{id:'T',name:'Teacher',maxWeeklyHours:10,maxDailyHours:3,soft:{preferDays:['Tue']}}],
        rooms: [{id:'R',name:'Room',type:'lecture',capacity:40}],
        courses: [{id:'C',code:'C',type:'lecture',contactHours:3,requiredRoomType:'lecture'}],
        sections: [{id:'S',label:'S',program:'CS',semester:1,strength:20,targetDays:3}],
        assignments: [{id:'A',courseId:'C',teacherId:'T',sectionIds:['S']}],
        constraints: {maxDaysPerSection:3,minDaysPerSection:1,maxDailyHours:3,maxTeacherDailyHours:3,enforceFourDay:true}
      });
      console.log(JSON.stringify({schema:'orarium.solve.request.v1', problem:compileEngineProblem(data), options:{timeLimitSec:1,seed:0}}));
    """
    process = subprocess.run(["node", "--input-type=module", "-e", script], cwd=root,
                             text=True, capture_output=True, check=True, timeout=10)
    status, result = post(server, json.loads(process.stdout))
    assert status == 200, result
    assert result["report"]["verification"]["hard_violations"] == 0
    assert len(result["schedule"]["placements"]) == 2


def test_first_valid_generation_stops_polishing_and_keeps_locked_placement(server):
    from orarium_engine.models import Placement

    problem = make_problem()
    locked = Placement("O1", 0, "Tue", 2, [2], "R1", 1)
    status, answer = post(server, {"schema": "orarium.solve.request.v1", "problem": problem.to_dict(),
                                   "locked": [locked.to_dict()], "options": {"firstValid": True, "timeLimitSec": 3}})
    assert status == 200 and answer["report"]["verification"]["hard_violations"] == 0
    assert answer["schedule"]["placements"] == [locked.to_dict()]
    attempt = answer["report"]["attempts"][0]
    if "cpsat" in attempt:
        # The CP-SAT candidate was accepted immediately: no polishing ran.
        assert "polish" not in attempt["cpsat"]
    else:
        assert attempt["tabu"]["iterations"] == attempt["lns"]["iterations"] == 0
        assert attempt["sa"] is None


@pytest.fixture
def clean_solve_slot():
    from orarium_engine import studio_server

    def reset():
        with studio_server._solve_gate:
            studio_server._solve_owner = None
            studio_server._solve_lease_until = 0.0

    reset()
    yield
    reset()


def test_solve_slot_uses_a_lease_and_ignores_stale_release(clean_solve_slot):
    from orarium_engine import studio_server

    token = studio_server._acquire_solve_slot(10, now=100.0)
    assert token is not None
    assert studio_server._acquire_solve_slot(10, now=105.0) is None
    expired = 100.0 + 10 + studio_server._SOLVE_LEASE_GRACE_SEC + 0.1
    replacement = studio_server._acquire_solve_slot(10, now=expired)
    assert replacement is not None and replacement is not token
    # A slow old worker finishing late must not clear the new owner.
    studio_server._release_solve_slot(token)
    assert studio_server._acquire_solve_slot(10, now=expired + 1) is None
    studio_server._release_solve_slot(replacement)
    assert studio_server._acquire_solve_slot(10, now=expired + 1) is not None


def test_active_solve_slot_returns_busy_then_recovers(server, clean_solve_slot):
    from orarium_engine import studio_server

    held = studio_server._acquire_solve_slot(30)
    request = {"schema": "orarium.solve.request.v1", "problem": make_problem().to_dict(),
               "options": {"timeLimitSec": 1, "seed": 0}}
    status, result = post(server, request)
    assert status == 503 and "already running" in result["error"]
    studio_server._release_solve_slot(held)
    status, result = post(server, request)
    assert status == 200 and result["report"]["verification"]["hard_violations"] == 0


def test_expired_solve_lease_does_not_block_the_next_request(server, clean_solve_slot):
    import time as _time

    from orarium_engine import studio_server

    studio_server._acquire_solve_slot(1, now=_time.monotonic() - 1000.0)
    request = {"schema": "orarium.solve.request.v1", "problem": make_problem().to_dict(),
               "options": {"timeLimitSec": 1, "seed": 0}}
    status, result = post(server, request)
    assert status == 200 and result["report"]["verification"]["hard_violations"] == 0
