# Timetable algorithm experiments

This directory is independent of the advisor interface. `algorithms.py` contains a seeded genetic algorithm and simulated annealing implementation using the production problem, placement domains and objective. Each run starts from the same seed-based constructive result (or a random complete domain assignment if construction fails), and independently verifies its best schedule. The objective is lexicographic: minimize hard violations before soft penalties. A result with verifier findings is not feasible.

Run a comparison on a canonical problem file:

```sh
python -m extra.research.compare path/to/problem.json --runs 10 --evaluations 500 --out results.json
```

The JSON contains each seed, runtime, independent verification, soft-score breakdown, best-solution convergence points and schedule, together with means and sample standard deviations. Both methods receive the same number of objective evaluations; constructing the initial timetable is timed but is outside that evaluation count. Runtime is measured, not fixed, and can differ between methods. Use `--population` and `--mutation` for sensitivity experiments. Run the command against separately prepared datasets of different sizes for scalability experiments. Do not infer statistical significance or production performance from a small evaluation budget; report parameters and infeasible runs with any comparison.

## Synthetic smoke run (2026-12-02)

On `tests/fixtures/studio-26-sections.json` (formerly `orarium-synthetic-fall2026-26sections.json`) converted by `examples/studio_dataset_to_problem.py`, with 26 sections, 52 allocations, 105 blocks, ten seeds 42–51, 20 objective evaluations per run, GA population 4 and mutation 0.08, all ten runs of each method passed independent verification. GA soft penalty mean 3341.7 (sample SD 150.88); SA mean 3340.1 (sample SD 150.97). Mean wall times were approximately 0.126 s and 0.125 s respectively, including construction. This intentionally tiny budget validates the workflow only; it does not establish which method is better. Scaling, sensitivity, error analysis, and substantive budgets remain outstanding.

A second run with the same fixture and seeds, 500 evaluations, population 12 and mutation 0.08 also produced 10/10 verified feasible runs for each method. GA soft penalty mean was 3341.7 (SD 150.88), SA 3340.1 (SD 150.97); mean runtimes were 0.685 s and 0.669 s, respectively. Best scores matched the short smoke run for each method. This suggests that, for this fixture and these seeds, the additional evaluations did not find better solutions; mutation and crossover may struggle to preserve feasibility in a tightly constrained schedule. This is an observation from one synthetic fixture, not a general performance claim.

For reproducible size and mutation sweeps, use `python -m extra.research.sweep problem.json --sizes 6 13 26 --rates 0 0.08 0.3 --runs 10 --evaluations 100 --out sweep.json`. Subsets retain only allocations whose complete section set is included; shared classes are never split. A synthetic sweep using those settings is recorded in `results/synthetic-sweep-2026-12-02.json`. All runs verified feasible; the 6-, 13-, and 26-section workloads contained 25, 54, and 105 blocks. At 26 sections, the three tested mutation rates produced identical best-score means and standard deviations, so this experiment did not show sensitivity to mutation. These sizes are nested subsets of one fixture, and 100 evaluations is a limited budget; the data does not establish scaling for arbitrary departments.

The preceding experiments used the random-initial-population GA at commit `d3c072c`. A follow-up seeded the initial GA population with one-block variations of the constructed timetable, then repeated the 500-evaluation 26-section run with the same ten seeds. The GA mean soft score was 3341.1 (SD 150.36), with 10/10 independently verified feasible; SA remained at mean 3340.1 (SD 150.97), 10/10 feasible. Only seed 48 changed for GA (3462 to 3456). Mean runtimes were 0.674 s and 0.666 s. This small improvement on one seed is not evidence of a general advantage; more diverse fixtures and budgets are needed.

## Hybrid CP-SAT benchmark

`hybrid_benchmark.py` compares three solver modes on the same datasets,
budgets and seeds: `custom` (the original custom-only search), `cpsat`
(OR-Tools CP-SAT feasibility only) and `hybrid` (CP-SAT feasibility first,
then custom polish). Datasets: `synthetic-22`
(`extra/datasets/orarium-synthetic-dataset.json`), `assignment-3`
(`extra/datasets/assignment-3.json`) and `studio-27`
(`extra/datasets/sample-27-sections.json`, the 27-section Studio workload on
which the custom-only search fails). Run it with:

```sh
pip install -e ".[solver]"
python3 -m extra.research.hybrid_benchmark --budgets 10 30 60 --seeds 42 43 44 45 --out results.json
```

The JSON records, for every run, the git commit and host, dataset and
problem SHA-256, feasibility, independent-verifier findings by type, soft
penalty, total wall time (end-to-end from the solve call through independent
verification), process CPU time, peak RSS, time-to-first-feasible
(CP-SAT solution callback; for the custom mode a `first_valid` probe bounds the
construction-to-first-verified time), coverage and failure reasons. Partial
drafts keep `status: partial_draft`, `coverage` and conflict-free verification
statistics instead of being reported as feasible. A repair trial then sends
the busiest teacher home for one day and re-places every class they teach that
day, recording repair time, selected/moved classes and whether minimal change
was proven. Set `--skip-repair` to omit that phase. Results depend on the
machine, load and OR-Tools version; report `host`, `git` and `options` from the
JSON with any comparison. CP-SAT numbers are acceleration evidence only and are
never presented as Assignment 3 results, which use the custom GA/SA code.
