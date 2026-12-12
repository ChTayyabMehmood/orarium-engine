# Archive

Nothing here is needed by the Studio or the production command line. Archived code may import the production engine; production code must never import `extra`.

| Folder | Contents |
|---|---|
| `research/` | Experimental genetic algorithm and annealing comparison, sweeps and recorded synthetic results |
| `benchmarks/` | Algorithm comparison, scale and change experiments, ITC-2007 and HSTT importers |
| `adapters/` | Legacy importer for the CCP dataset format |
| `docs/` | Superseded planning documents; they do not describe the current system |
| `tests/` | Tests for the archived code (also collected by `pytest -q`) |

Datasets live in the top-level [`datasets/`](../datasets/) folder: `assignment-3.json`,
`orarium-synthetic-dataset.json`, historical development fixtures, and the converted
official Fall 2026 department workbook.

The production engine keeps its own construction, search and simulated annealing.
