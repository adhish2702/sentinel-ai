# Testing

| Group | Tests | Covers |
| --- | --- | --- |
| `tests/unit/ml`, `tests/unit/data`, `test_architecture.py` | 119 | Features without look-ahead, models, calibration, parsing, import direction |
| `tests/unit/nlp` | 107 | Name recognition, answers, reports, number checks, provider adapters |
| `tests/unit/mlops` | 52 | Training orchestration, drift, experiments, Docker and Compose files |
| `tests/unit/cv`, `tests/unit/deep` | 60 | Tracking and distances on drawn clips with known answers, networks, sequences, anomaly scores |
| `tests/integration` | 163 | API with a real PostgreSQL database: access, password reset, phones, uploads, jobs, worker, many requests at once |
| `frontend/src/**/*.test.ts(x)` | 59 | Routing, error pages, password reset, phone connection, copying, search, notifications, chat, report text, model names, scouting profiles, video positions |

## Run them

```bash
python -m pytest                          # everything
python -m pytest -m "not slow"            # without the tests that train models
python -m ruff check .
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run lint
```

`python scripts/check.py` runs the checks together.

Integration tests need the PostgreSQL server from `.env`. They create their own databases, named `sentinel_test*`, and refuse any
other name, so they never touch the `sentinel` database. No test calls a remote language model.

## Rules

- A fixed fault gets a test that fails without the fix.
- Match features are tested for look-ahead: changing a later result must not change an earlier feature.
- Measurements are tested against known answers: a drawn clip with a known distance, a league table counted by hand.
- Tests that take more than ten seconds are marked `slow`.

## Checked by hand

Every page was looked at in Chrome at 390, 768, 1280 and 1920 pixels wide. Not automated: there are no browser tests in the repository.

The pages of the Android app ran in Chrome with Capacitor's own bridge script and a stand-in for the Android side: connecting, sign-in, back
button, links, a computer that is off. The app file was checked for signature, permissions and personal data.
