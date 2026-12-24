# Development guide

## Layout of a working copy

Code lives in the repository. Everything heavy and regenerable lives in `SENTINEL_RUNTIME_DIR` (see `.env`): raw events,
model artifacts, uploads, the MLflow store and, on the original development machine, the virtual environment and the
PostgreSQL data directory. Keep the runtime directory outside OneDrive or Dropbox.

On the original development machine:

| What | Where |
| --- | --- |
| Python | `C:/Users/<you>/.sentinel-ai/venv/Scripts/python.exe` (3.13) |
| Add a package | `C:/Users/<you>/.sentinel-ai/venv/Scripts/uv pip install --python <that python> --no-cache <pkg>` |
| PostgreSQL | project cluster on port 5433, databases `sentinel` and `sentinel_test`. Never use the system service on 5432 |
| Secrets | `.env` only. Never print, log or commit its values |

Set `PYTHONUTF8=1` in Windows shells, otherwise accented player names can crash `print`.

## Working rules

1. Each path has one owner, listed in [INTEGRATION_CONTRACTS.md](INTEGRATION_CONTRACTS.md).
2. Never invent data. If something cannot be computed from the sources, return null and say why in the UI.
3. No placeholder features: no dead buttons, no fake charts, no `TODO` paths reachable by a user.
4. Never swallow exceptions silently. Degrade only where the interface says so, and tell the user.
5. Chronological splits only for match models.
6. Tests must use the `sentinel_test` database or in-memory frames, never write to `sentinel`.
7. Every model run goes through `shared.tracking` and `shared.registry`.
8. Limit parallelism to 6 workers. The machine has 8 cores and 24 GB RAM, shared with everything else.
9. Keep commands short: split independent checks and run them together, mark tests over 10 seconds with `slow`.
10. Code style: `ruff check .` must pass; type hints on public functions; comments explain why, not what.

## Daily commands

```bash
python -m ml_engine.data.download      # raw sources, resumable
python -m alembic upgrade head         # schema
python -m ml_engine.data.ingest        # load the database and export parquet
python -m mlops.train --pipeline all   # train and register every model
python -m uvicorn backend.main:app --reload --port 8000
python -m backend.worker               # video, training, ingestion and drift jobs
npm --prefix frontend run dev          # http://localhost:5173
pytest -m "not slow"                   # fast suite
```
