"""The official workbook parser reproduces the committed dataset counts."""

import hashlib
import json
from pathlib import Path

import pytest

pytest.importorskip("openpyxl")

from tools.import_official_timetable import build, parse_workbook

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / "datasets" / "official"
WORKBOOK = OFFICIAL / "BS-CS-IT-Timetable-Fall-2026.xlsx"


def test_workbook_hash_and_counts_match_the_committed_manifest():
    manifest = json.loads((OFFICIAL / "bs-cs-it-fall-2026-manifest.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(WORKBOOK.read_bytes()).hexdigest() == manifest["source_sha256"]
    rows, _ = parse_workbook(WORKBOOK)
    dataset, schedule, built = build(rows, WORKBOOK)
    for key in ("sections", "teachers", "rooms", "courses", "allocations", "blocks",
                "visiting_teachers"):
        assert built[key] == manifest[key], key
    assert len(dataset["assignments"]) == manifest["allocations"]
    assert len(schedule["sessions"]) == manifest["blocks"]
    assert all(c["requiredRoomType"] == "lab" for c in dataset["courses"]
               if c["type"] == "lab")
