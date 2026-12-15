"""Solver mode selection, resource profiles and capability reporting.

The Studio owns the user's choice; this module is the single source of truth
for turning the two Settings toggles into a runnable mode and for describing
what each mode is allowed to do.  It deliberately has no OR-Tools import so it
works on a cloud host where the optional solver extra is absent.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

HYBRID = "hybrid"
CPSAT = "cpsat"
CUSTOM = "custom"
MODES = (HYBRID, CPSAT, CUSTOM)

MODE_LABELS = {
    HYBRID: "Hybrid (CP-SAT + Orarium custom engine)",
    CPSAT: "CP-SAT only",
    CUSTOM: "Orarium custom engine only",
}

CLOUD = "cloud"
LOCAL = "local"
PROFILES = (CLOUD, LOCAL)

# Cloud is deliberately conservative: one search worker, a short wall-clock
# budget and no speculative polishing. Local keeps the full hybrid workflow.
PROFILE_DEFAULTS = {
    CLOUD: {"workers": 1, "timeBudgetSec": 240, "polish": False},
    LOCAL: {"workers": 0, "timeBudgetSec": 120, "polish": True},
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "cpsatEnabled": True,
    "customEnabled": True,
    "mode": HYBRID,
    "profile": LOCAL,
    "workers": 0,            # 0 = automatic (capped by the backend)
    "timeBudgetSec": 120,
    "seed": 42,
    "speed": "quick",
    "quickSec": 30,
    "thoroughSec": 120,
}


class SolverConfigurationError(ValueError):
    """A settings combination that cannot be run."""


def mode_for(cpsat_enabled: bool, custom_enabled: bool) -> str:
    """Derive the active mode from the two toggles.

    Both engines off is an invalid configuration rather than a silent fallback
    to one of them.
    """
    if cpsat_enabled and custom_enabled:
        return HYBRID
    if cpsat_enabled:
        return CPSAT
    if custom_enabled:
        return CUSTOM
    raise SolverConfigurationError(
        "At least one scheduling engine must stay enabled. Enable CP-SAT, the "
        "Orarium custom engine, or both."
    )


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() not in {"", "0", "false", "off", "no"}
    return default


def _as_int(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(low, min(high, number))


def normalize_settings(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate and canonicalise the persisted solver settings.

    Older Studio saves only carry ``speed``/``quickSec``/``thoroughSec``/``seed``;
    they remain valid and default to Hybrid, exactly as before.
    """
    source = dict(DEFAULT_SETTINGS)
    if isinstance(raw, dict):
        source.update({k: v for k, v in raw.items() if v is not None})

    # Accept either toggle spelling and the legacy explicit mode name.
    if "cpsatEnabled" not in (raw or {}) and "customEnabled" not in (raw or {}):
        legacy = str((raw or {}).get("mode", "")).lower()
        if legacy in MODES:
            source["cpsatEnabled"] = legacy in (HYBRID, CPSAT)
            source["customEnabled"] = legacy in (HYBRID, CUSTOM)

    cpsat_enabled = _as_bool(source.get("cpsatEnabled"), True)
    custom_enabled = _as_bool(source.get("customEnabled"), True)
    mode = mode_for(cpsat_enabled, custom_enabled)

    profile = str((raw or {}).get("profile") or _default_profile() or LOCAL).lower()
    if profile not in PROFILES:
        profile = LOCAL

    defaults = PROFILE_DEFAULTS[profile]
    workers = _as_int(source.get("workers"), defaults["workers"], 0, 64)
    if profile == CLOUD:
        workers = 1
    time_budget = _as_int(source.get("timeBudgetSec"), defaults["timeBudgetSec"], 1, 300)

    return {
        "cpsatEnabled": cpsat_enabled,
        "customEnabled": custom_enabled,
        "mode": mode,
        "modeLabel": MODE_LABELS[mode],
        "profile": profile,
        "workers": workers,
        "timeBudgetSec": time_budget,
        "seed": _as_int(source.get("seed"), 42, 0, 2**31 - 1),
        "speed": str(source.get("speed", "quick")),
        "quickSec": _as_int(source.get("quickSec"), 30, 5, 300),
        "thoroughSec": _as_int(source.get("thoroughSec"), 120, 10, 300),
        "polish": bool(defaults["polish"]),
    }


def settings_path() -> Path:
    """Where the server remembers the last accepted configuration."""
    if local := os.environ.get("ORARIUM_DATA_DIR"):
        return Path(local) / "solver-settings.json"
    root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "orarium" / "solver-settings.json"


def load_settings() -> dict[str, Any]:
    from . import store

    if store.is_postgres():
        try:
            raw = store.get_store().get_setting("solver")
            return normalize_settings(raw) if raw else normalize_settings()
        except store.StorageError:
            # Fail closed would hide the Settings UI; the API reports the
            # storage error separately. Returning defaults keeps health usable.
            return normalize_settings()
    path = settings_path()
    try:
        return normalize_settings(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return normalize_settings()


def save_settings(raw: dict[str, Any]) -> dict[str, Any]:
    from . import store

    settings = normalize_settings(raw)
    if store.is_postgres():
        store.get_store().set_setting(settings, "solver")
        return settings
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(settings, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)
    return settings


def effective_workers(settings: dict[str, Any], available: int | None = None) -> int:
    """Worker count for a run, respecting the cloud hard cap."""
    configured = _as_int(settings.get("workers"), 0, 0, 64)
    if settings.get("profile") == CLOUD:
        return 1
    if configured > 0:
        return configured
    detected = available if available is not None else (os.cpu_count() or 4)
    return max(1, min(int(detected), 8))


def mode_requires_cpsat(mode: str) -> bool:
    return mode in (HYBRID, CPSAT)


def effective_time_limit(settings: dict[str, Any], requested: float, profile: str | None = None) -> float:
    """Apply the profile's strict budget; cloud runs never exceed it."""
    profile = profile or settings.get("profile", LOCAL)
    if profile == CLOUD:
        default = PROFILE_DEFAULTS[CLOUD]["timeBudgetSec"]
        configured = _as_int(settings.get("timeBudgetSec"), default, 1, 300)
        budget = configured if settings.get("profile") == CLOUD else default
        return max(1.0, min(float(requested), float(budget)))
    return float(requested)


def platform_seconds() -> float:
    """The hard function ceiling (Vercel Hobby: 300 s with Fluid compute)."""
    return float(_as_int(os.environ.get("ORARIUM_MAX_FUNCTION_SECONDS"), 300, 30, 900))


def _default_profile() -> str:
    """The profile used when a save does not name one.

    Production defaults to the conservative cloud profile unless the operator
    explicitly chooses otherwise; local development keeps the local profile.
    """
    configured = os.environ.get("ORARIUM_DEFAULT_PROFILE", "").strip().lower()
    if configured in PROFILES:
        return configured
    environment = os.environ.get("ORARIUM_ENVIRONMENT", "").strip().lower()
    return CLOUD if environment in {"production", "prod"} else ""


def function_limit_active() -> bool:
    """Whether the platform's function ceiling must shape this request."""
    return bool(os.environ.get("ORARIUM_MAX_FUNCTION_SECONDS", "").strip()
                or os.environ.get("ORARIUM_ENVIRONMENT", "").strip().lower() in {"production", "prod"})


def run_controls(settings: dict[str, Any], *, profile: str | None = None,
                 workers: Any = None) -> dict[str, Any]:
    """Normalized resources for one solve or repair request."""
    profile = profile or settings.get("profile", LOCAL)
    if profile not in PROFILES:
        raise SolverConfigurationError(f"Unknown resource profile: {profile!r}.")
    merged = {**settings, "profile": profile}
    if workers is not None:
        merged["workers"] = workers
    return {
        "profile": profile,
        "workers": effective_workers(merged),
        "polish": bool(PROFILE_DEFAULTS[profile]["polish"]),
        "timeBudgetSec": _as_int(settings.get("timeBudgetSec"),
                                 PROFILE_DEFAULTS[profile]["timeBudgetSec"], 1, 300),
    }


def public_settings(settings: dict[str, Any] | None = None,
                    ortools_available: bool = True) -> dict[str, Any]:
    """Settings plus everything the Settings page needs to explain them."""
    current = normalize_settings(settings if settings is not None else load_settings())
    ready = ortools_available or not mode_requires_cpsat(current["mode"])
    return {
        **current,
        "ortools": bool(ortools_available),
        "modeReady": ready,
        "warning": (None if ready else
                    "OR-Tools CP-SAT is not installed on this computer. "
                    "Enable the Orarium custom engine or install the solver extra."),
        "modes": [{"key": key, "label": MODE_LABELS[key]} for key in MODES],
        "profiles": {key: dict(value) for key, value in PROFILE_DEFAULTS.items()},
        "capabilities": constraint_coverage(),
    }


# Every mandatory rule the Studio can express. The status is per backend; a
# missing capability is shown to the operator instead of silently ignored.
HARD_CONSTRAINTS = [
    ("teacher_conflict", "Teacher double-booking", "modelled", "modelled"),
    ("section_conflict", "Section double-booking", "modelled", "modelled"),
    ("room_conflict", "Room double-booking", "modelled", "modelled"),
    ("teacher_availability", "Teacher availability and hard-unavailable periods", "modelled", "modelled"),
    ("visiting_availability", "Strict visiting-faculty availability", "modelled", "modelled"),
    ("room_availability", "Room and laboratory availability", "modelled", "modelled"),
    ("lab_compatibility", "Laboratory compatibility and mixed-use rooms", "modelled", "modelled"),
    ("contact_hours", "Contact hours and teaching allocations", "modelled", "modelled"),
    ("consecutive_blocks", "Consecutive teaching blocks", "modelled", "modelled"),
    ("daily_weekly_caps", "Daily and weekly workload limits", "modelled", "modelled"),
    ("closures", "Institutional closures and reserved periods", "modelled", "modelled"),
    ("locked_classes", "Locked classes and fixed placements", "modelled", "modelled"),
    ("section_days", "Student teaching-day targets (hard when enabled)", "modelled", "modelled"),
    ("section_gaps", "Hard section gap cap when enabled", "modelled", "modelled"),
    ("course_spread", "Distinct days for split courses when hard", "modelled", "modelled"),
]

SOFT_OBJECTIVES = [
    ("student_gaps", "Minimum total student gaps", "modelled", "modelled"),
    ("weekly_excess", "Weekly gaps above the two-gap target", "modelled", "modelled"),
    ("gap_excess", "Gaps longer than the acceptable run", "modelled", "modelled"),
    ("fragmentation", "Compact class groups", "modelled", "modelled"),
    ("teaching_days", "Four or fewer teaching days; three where feasible", "modelled", "modelled"),
    ("min_days", "Preferred minimum teaching days", "modelled", "modelled"),
    ("early_start", "Early starts on short teaching days", "modelled", "modelled"),
    ("teacher_preferences", "Teacher time and day wishes", "modelled", "modelled"),
    ("visiting_preferences", "Visiting-teacher wishes (protected weight)", "modelled", "modelled"),
    ("room_fit", "Well-sized rooms", "modelled", "modelled"),
    ("room_stability", "Room stability and movement penalties", "modelled", "modelled"),
    ("course_spread", "Spread a split course across the week", "modelled", "modelled"),
    ("teacher_balance", "Balanced teacher days (not modelled by CP-SAT)", "custom-only", "modelled"),
    ("teacher_idle", "Fewer idle periods for teachers", "modelled", "modelled"),
    ("teacher_visits", "Fewer campus visits for teachers", "modelled", "modelled"),
    ("fairness", "Fairness between parallel sections", "modelled", "modelled"),
    ("lunch", "Lunch-period protection", "modelled", "modelled"),
    ("last_period", "Avoid theory in the last period", "modelled", "modelled"),
]


def constraint_coverage() -> dict[str, Any]:
    """Capability matrix used by ``/api/health`` and the Settings page."""
    return {
        "hard": [
            {"key": key, "label": label, "cpsat": cpsat, "custom": custom}
            for key, label, cpsat, custom in HARD_CONSTRAINTS
        ],
        "soft": [
            {"key": key, "label": label, "cpsat": cpsat, "custom": custom}
            for key, label, cpsat, custom in SOFT_OBJECTIVES
        ],
        "unsupported": [],
        "notes": [
            ("CP-SAT proves optimality only for the weighted objective it was given; "
             "the independent verifier remains the final authority."),
            ("s6_teacher_balance (even teacher days) is not modelled by CP-SAT; the "
             "custom engine scores it and hybrid polishing can still improve it."),
            "The custom engine is heuristic and never claims mathematical optimality.",
        ],
    }
