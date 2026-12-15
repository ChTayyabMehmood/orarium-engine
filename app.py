"""Vercel entrypoint.

Vercel's Python runtime looks for an ASGI ``app`` in a supported entrypoint
file. Keeping this file at the repository root also makes the whole project
(including ``frontend/`` and ``orarium_engine/``) part of the function bundle.
The implementation lives in :mod:`orarium_engine.cloud`.
"""

from orarium_engine.cloud import app

__all__ = ["app"]