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

"""Single-department weekly timetable engine with independent verification."""

from .models import (
    DEFAULT_RULES,
    Course,
    Offering,
    Placement,
    Problem,
    Room,
    Schedule,
    Section,
    SlotWindow,
    Teacher,
    TimeGrid,
)
from .search import SolveOptions, solve
from .synthetic import import_synthetic_problem
from .validation import validate_problem
from .verifier import verify, verify_summary

__all__ = [
    "DEFAULT_RULES",
    "Course",
    "Offering",
    "Placement",
    "Problem",
    "Room",
    "Schedule",
    "Section",
    "SlotWindow",
    "SolveOptions",
    "Teacher",
    "TimeGrid",
    "import_synthetic_problem",
    "solve",
    "validate_problem",
    "verify",
    "verify_summary",
]
