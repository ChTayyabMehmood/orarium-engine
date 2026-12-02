"""Research methods share constraints and reproduce results for fixed seeds."""

from research.algorithms import compare_run
from research.compare import experiment
from .test_parity import make_problem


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
