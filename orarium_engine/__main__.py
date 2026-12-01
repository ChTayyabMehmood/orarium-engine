# ============================================================================
# ORARIUM ENGINE  ·  PHASE 19 / 20  ·  Module entry point
# File: __main__.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Allow python -m orarium_engine to reach the CLI without a wrapper script.
#
# DESIGN NOTES
# - Small but important for installable-package ergonomics.
# - Completes the importable-library story begun in phase 05.
# ============================================================================

from .cli import main

if __name__ == "__main__":
    main()
