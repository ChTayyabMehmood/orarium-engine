# Timetable Studio

Plain ES modules with no build step or framework. Run it from the repository root:

```bash
python3 run_frontend.py
node frontend/tests/engine.test.mjs
```

- Operating it: [user guide](../docs/USER_GUIDE.md)
- File responsibilities: [architecture](../docs/ARCHITECTURE.md#studio-modules)
- Timetable rules are checked only by the Python engine; do not add rule checks here.
- Dataset and templates: [data](../docs/DATA.md)
- Server contract: [API](../docs/API.md)

`vendor/` holds self-hosted Manrope, IBM Plex Mono and Phosphor icons.
