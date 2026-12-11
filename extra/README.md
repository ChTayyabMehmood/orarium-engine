# Archive

Nothing here is needed by the Studio or the production command line. Archived code may import the production engine; production code must never import `extra`.

| Folder | Contents |
|---|---|
| `research/` | Experimental genetic algorithm and annealing comparison, sweeps and recorded synthetic results |
| `benchmarks/` | Algorithm comparison, scale and change experiments, ITC-2007 and HSTT importers |
| `adapters/` | Legacy importer for the CCP dataset format |
| `datasets/` | Historical development datasets (`dataset_1_constraints.json` is used by the CCP test); `assignment-3.json` is the anonymized assignment benchmark; `orarium-synthetic-dataset.json` is the newer synthetic department used for regression testing (verified feasible) |
| `docs/` | Superseded planning documents; they do not describe the current system |
| `tests/` | Tests for the archived code (also collected by `pytest -q`) |

The production engine keeps its own construction, search and simulated annealing.
