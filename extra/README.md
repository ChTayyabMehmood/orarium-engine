# Archived research and benchmarks

This directory preserves assignment research and out-of-scope benchmark work. It is not needed by Studio or the production command-line interface.

- `research/`: experimental genetic algorithm, annealing comparison, sweeps, recorded synthetic results, and usage notes.
- `benchmarks/`: legacy algorithm-comparison and scale/change experiments and ITC-2007/HSTT importers.
- `tests/`: regression tests for the archived code. Run them with `pytest -q extra/tests` from the repository root.

The production engine retains its own simulated annealing, construction and search routines, which are used by the normal solver. Archived code may import the production model; production code must not import `extra`.
