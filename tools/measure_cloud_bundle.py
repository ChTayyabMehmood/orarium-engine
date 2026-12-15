"""Estimate the Vercel Python function bundle before deploying.

Vercel bundles the project files that are not excluded plus installed runtime
dependencies. This tool sums the runtime packages from ``requirements.txt``
(and their measured installs) with the app code and the static Studio, ignoring
the directories that ``vercel.json``/``.vercelignore`` remove.

Run from the repository root:

    python tools/measure_cloud_bundle.py --out tools/cloud_bundle_measurement.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_PACKAGES = (
    "fastapi", "starlette", "pydantic", "pydantic_core", "anyio", "sniffio",
    "ortools", "numpy", "pandas", "google.protobuf", "absl", "immutabledict",
    "psycopg", "psycopg_binary", "typing_extensions", "annotated_types",
)
EXCLUDED = ("extra", "tests", "docs", "datasets", "tools", "examples",
            "University_Final_Timetable", ".venv", ".git", ".orarium",
            "__pycache__", ".pytest_cache", ".ruff_cache", "engine_output")


def directory_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total


def package_path(name: str) -> Path | None:
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        return None
    if spec is None or spec.origin is None:
        return None
    origin = Path(spec.origin)
    # A package directory is one level above its __init__; a module is the file.
    return origin.parent if origin.name == "__init__.py" else origin


def project_size() -> int:
    total = 0
    for item in ROOT.rglob("*"):
        if not item.is_file():
            continue
        relative = item.relative_to(ROOT)
        if any(part in EXCLUDED for part in relative.parts):
            continue
        if item.suffix in {".pyc", ".pyo", ".log"}:
            continue
        try:
            total += item.stat().st_size
        except OSError:
            pass
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "tools" / "cloud_bundle_measurement.json")
    args = parser.parse_args()
    packages = {}
    for name in RUNTIME_PACKAGES:
        path = package_path(name)
        if path is not None:
            packages[name] = {"path": str(path), "bytes": directory_size(path)}
    app = directory_size(ROOT / "orarium_engine")
    frontend = directory_size(ROOT / "frontend")
    project = project_size()
    runtime = sum(entry["bytes"] for entry in packages.values())
    total = runtime + project
    result = {
        "schema": "orarium.cloud_bundle.v1",
        "standard_limit_mb": 500,
        "large_functions_limit_mb": 5120,
        "packages": {name: round(entry["bytes"] / 1048576, 1) for name, entry in packages.items()},
        "runtime_mb": round(runtime / 1048576, 1),
        "app_code_mb": round(app / 1048576, 1),
        "frontend_mb": round(frontend / 1048576, 1),
        "project_mb": round(project / 1048576, 1),
        "estimated_bundle_mb": round(total / 1048576, 1),
        "within_standard_limit": total <= 500 * 1048576,
        "note": ("Estimated from this machine's Linux installs. Confirm the exact "
                 "number in the Vercel build log; Vercel also adds the Python "
                 "runtime and its own bootstrap."),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()