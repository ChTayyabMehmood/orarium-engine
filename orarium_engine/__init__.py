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
