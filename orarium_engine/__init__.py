# ============================================================================
# ORARIUM ENGINE  ·  PHASE 05 / 20  ·  Public API surface
# File: __init__.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Define the small, stable set of symbols that external callers are allowed to rely on.
#
# DESIGN NOTES
# - Everything else is internal and may change between minor releases.
# - Exposing solve()/verify() here is what makes v0.1.0 a real API freeze.
# ============================================================================

"""Near-optimal weekly university timetable engine."""

from .models import (
    Course, Offering, Placement, Problem, Room, Schedule, Section, SlotWindow,
    Teacher, TimeGrid, DEFAULT_RULES,
)
from .importer import ImportOptions, ImportReport, import_real_workbook
from .search import SolveOptions, solve
from .verifier import verify, verify_summary

__all__ = [
    "Course", "Offering", "Placement", "Problem", "Room", "Schedule", "Section",
    "SlotWindow", "Teacher", "TimeGrid", "DEFAULT_RULES",
    "ImportOptions", "ImportReport", "import_real_workbook",
    "SolveOptions", "solve", "verify", "verify_summary",
]
