"""Research methods share constraints and reproduce results for fixed seeds."""

from extra.research.algorithms import compare_run
from extra.research.assignment_benchmark import measure
from extra.research.compare import experiment
from extra.research.sweep import sweep
from tests.test_parity import make_problem


def test_methods_are_seeded_and_independently_verified():
    problem = make_problem()
    for method in ('ga', 'sa'):
        first = compare_run(problem, method, seed=12, evaluations=25, population_size=4)
        second = compare_run(problem, method, seed=12, evaluations=25, population_size=4)
        assert first['schedule'] == second['schedule']
        assert first['convergence'] == second['convergence']
        assert first['verification']['hard_violations'] == 0
        assert first['evaluations'] == 25


def test_experiment_reports_independent_seeds_and_statistics():
    result = experiment(make_problem(), runs=2, evaluations=10, population_size=4)
    assert len(result['runs']) == 4
    assert result['summary']['ga']['runs'] == 2
    assert result['summary']['sa']['verified_feasible'] == 2
    assert result['summary']['ga']['runtime_sec']['stdev'] >= 0


def test_benchmark_keeps_raw_runs_and_records_the_manifest():
    result = measure(make_problem(), evaluations=10, keep_raw=True)
    assert result["options"]["keep_raw"] is True
    assert all("schedule" in row for row in result["runs"])
    assert all("violations" in row["verification"] for row in result["runs"])
    assert "commit" in result["host"] and "platform" in result["host"]


def test_sweep_reports_real_workload_and_parameters():
    result = sweep(make_problem(), sizes=[1], rates=[0, 0.3], runs=1, evaluations=6, population_size=3)
    assert result['scaling'][0]['sections'] == 1
    assert result['scaling'][0]['blocks'] == 1
    assert [entry['mutation'] for entry in result['sensitivity']] == [0, 0.3]
