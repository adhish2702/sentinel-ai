# Health audit, 24 December 2026

**Update, 25 December 2026:** all issues are closed except 17, which waits for new releases of two packages. The first sections
describe the state at the time of the audit. The current state is under [Fix log](#fix-log) and [Final run](#final-run).

Feature work was stopped for this audit. Every line below comes from a command that was run, not from an agent's word.

## Summary

- The backend, worker, database and frontend all start and talk to each other. 40 of 43 different API calls tried with a real login succeeded.
- No agent crashed. Their transcripts hold 374 tool calls: 17 were cancelled and 18 returned an error.
- Before the fixes, 305 Python tests passed and 5 failed. The frontend had no tests, and its test command could not start.
- Two parts of the product are unfinished rather than broken: the AI analyst (no answer or report code) and 17 of 22 frontend pages (empty files).

## The 12 checks (state before the fixes)

| # | Check | Result |
|---|---|---|
| 1 | Directory and Git | No commits yet. No conflict or leftover merge files. |
| 2, 3 | Agent failures and causes | Listed below. |
| 4 | Shared files, conflicts | No agent changed a shared file. One conflict in the design: `ml_engine` and `recommendation_engine` import each other (issue 5). |
| 5 | Dependencies | Python: 240 packages, compatible by `pip check`, but Evidently cannot be imported (8) and one package is not listed (7). npm: complete. |
| 6 | PostgreSQL | Running on port 5433, migrations current. 25,712 matches, 2,176 players, 37,888 shots. |
| 7 | FastAPI | Cold start in 17 s, health check 200. |
| 8 | React | Dev server 200, type check, lint and production build pass. 17 pages are blank (2). |
| 9 | Frontend against backend | 63 schemas compared, no field mismatch. Every path the client calls exists in the backend. |
| 10 | Models and data | 5 models registered, active and loadable. Three deep learning models were never trained (10). |
| 11 | RAG | Search works: 5,278 passages indexed. Answering does not: the code was never written (1). |
| 12 | Tests | 305 passed, 5 failed (3, 4, 5, 6). |

## Issues in the project

| # | Problem and actual error | Root cause | Files | Critical | Recommended fix |
|---|---|---|---|---|---|
| 1 | Chat, player report and match summary return 503: `The component 'nlp_engine.chatbot.analyst' is not installed on this server`, same for `.reports` | The two modules were never written. The call that would have saved `reports.py` was cancelled | `nlp_engine/chatbot/` | Yes | Write both on top of the existing tools, with tests |
| 2 | 17 pages, including the start page `/`, show nothing | They are one-line stubs, `return null`, placed so that the router compiles | `frontend/src/features/*` | Yes | Say plainly that a page is not built; send `/` to the dashboard. Build the pages later |
| 3 | If one page file fails to load, the whole app goes blank. No error is logged | React Router cuts the page tree at the first route still marked `lazy`. A failed route keeps that mark, so only the empty outer guard is drawn | `frontend/src/app/router.tsx` | Yes | Catch the failure in the loader and raise it while drawing, where the error page can handle it |
| 4a | `assert 'hunter2' not in answer.text`: a rejected sign-up sends the password back in the error | FastAPI's default handler repeats the input | `backend/core/errors.py` | Yes | Own handler without `input` |
| 4b | `NaN` in a request gives 500, not 422 | Same handler: `NaN` cannot be written as JSON | same | No | Same fix |
| 4c | A media link with a malformed job id gives 500, not 404. It needs a valid signature, so outsiders cannot trigger it | `uuid.UUID()` is called on it unchecked | `backend/services/videos.py` | No | Treat it as an invalid link |
| 5 | `ml_engine\training\players.py imports recommendation_engine` | My contract put player training in `ml_engine` although it needs the scoring code in `recommendation_engine` | `ml_engine/training/players.py`, `mlops/train.py`, `dvc.yaml` | No | Move the file to `recommendation_engine/training.py` |
| 6 | `test_prediction_is_consistent`: `assert 0.345 > 0.770` | The test data, not the model. The simulated league played every few days and its season was over, both outside what the model was fitted on. On real data 0 of 1,752 fixtures break the rule | `tests/unit/ml/test_match_outcome.py` | No | Weekly simulated schedule, mid-season, all pairings |
| 7 | `ModuleNotFoundError: No module named 'imageio_ffmpeg'` on a fresh install | Installed by hand, never listed | `requirements.txt` | Yes | List it |
| 8 | `ImportError: cannot import name 'infer_dtype_from_object'` when importing Evidently | Evidently 0.7.23, the newest release, does not support pandas 3 | `requirements.txt`, `mlops/drift.py` | No | Drift already runs on scipy. Drop the unusable pin until Evidently supports pandas 3 |
| 9 | GPU build of PyTorch missing: `2.16.0+cpu False` | My install stalled for 40 minutes at 0.77 GB with an idle connection. A second download by an agent shared the bandwidth | environment | No | Finish the partial download, verify its checksum, install |
| 10 | No deep learning model, no tests for `deep_learning`, `computer_vision` and `nlp_engine` | Work not reached: waiting for issue 9, and the CPU was at 100% | `deep_learning/`, `tests/unit/` | No | Next development step |
| 11 | `npm test` cannot start: `src/test/setup.ts` is missing | Configured, never written | `frontend/vite.config.ts` | No | Add the file and first tests |
| 12 | `No team called 'Barca'` | The nickname also matches Espanyol's alias | `nlp_engine/tools/entities.py` | No | Prefer the exact nickname |
| 13 | `model_quality` presents cluster and outlier counts as held-out test results | Wrong label for models that have no test score | `nlp_engine/tools/predictions.py` | No | Separate the two kinds |
| 14 | First prediction after a start takes 13.5 s, later ones 0.13 s | The first prediction imported PyTorch (11.6 s) only to find that no deep learning model is trained. My first explanation, the match history, was wrong: it takes 1.6 s | `ml_engine/prediction/match.py`, `backend/core/engines.py` | No | Check the model registry first; warm up one full prediction at start |
| 15 | Stored player profiles are older than the last scoring fixes | The retraining call was cancelled | database | No | Retrain the player models |
| 16 | Ruff reports 9 style errors | Unused imports and import order | `migrations/`, `ml_engine/`, `nlp_engine/` | No | Fix |
| 17 | pip-audit: CVE-2026-92786 (lightgbm 4.7.0), CVE-2026-137940 (pillow 13.0.0). Reported by an agent, not checked by me | No fixed release was listed | `requirements.txt` | No | Check again before release |
| 18 | The video analysis assigns the referee to a team | Teams are split by shirt colour only | `computer_vision/` | No | Listed as a limitation; improve later |

## Failed agent tasks

### Cancelled calls (17)

Error, the same each time: `This call has not run, because a message for you came first.`

Root cause: a message to a working agent cancels the call it is making. Most came from me, the coordinator. Not critical: the work was repeated, except for the last three rows.

| Agent | Cancelled | Repeated |
|---|---|---|
| Backend | 4 | Yes |
| Frontend | 4 | Yes |
| MLOps | 3 | Yes |
| GenAI | 1 | Yes |
| ML | 2 | Yes |
| GenAI | `reports.py` and two fixes | No, issues 1, 12, 13 |
| ML | Retraining the player models | No, issue 15 |
| Frontend | Team and prediction pages, label fixes | No, issue 2 |

Fix: no messages to an agent while it works.

### Calls that returned an error (18)

| Agent | Error | Root cause | Critical | State |
|---|---|---|---|---|
| DL+CV | `No module named 'imageio_ffmpeg'` | Install was queued behind the PyTorch install | Yes | Issue 7 |
| DL+CV | Exit code 1 on preview downloads | 115 s limit reached | No | Not needed |
| GenAI | `AmbiguousColumn: "statsbomb_id"` | Mistake in a one-off query | No | Corrected |
| GenAI | `No module named 'nlp_engine.chatbot.analyst'`, `.reports` | Modules not written | Yes | Issue 1 |
| GenAI | `cannot access '.../nlp/index'` | Looked before the build had finished | No | Index exists |
| GenAI | Exit codes 1 and 2 (two calls) | A search without a match | No | Harmless |
| Backend | `tail: option used in invalid context` | Shell syntax; the API had started | No | Harmless |
| Backend | Ruff: 2 errors | Lint comments | No | Fixed |
| Frontend | Palette check `FAILED` | Two chart colours were too close | No | Colours replaced |
| Frontend | `Cannot navigate to invalid URL` | Git Bash rewrote the path | No | Fixed |
| MLOps | `No module named 'jsonschema'` | Tool missing in the environment | No | Separate environment used |
| MLOps | Ruff: 2 errors | Style | No | Fixed |
| MLOps | Exit code 255 in the `setup.ps1` test | The test cut the output pipe | No | Script passes |
| MLOps | Exit codes 1 and 2 (four calls) | Searching or listing files that did not exist yet | No | Harmless |

Several long commands also passed their time limit, because six agents, training and a video analysis shared one CPU. Fix: at most two heavy jobs at once.

## Fix log

| Issue | State | Evidence |
|---|---|---|
| 1 Analyst and reports | Fixed | 125 figures from answers and reports compared with the database, 0 differ. Tests for both modules |
| 2 Blank pages | Fixed | All pages are built and were used in a browser. A test loads every address |
| 3 Whole app blank | Fixed | Reproduced and re-tested in a browser, plus a test |
| 4a, 4b, 4c Error answers | Fixed | The three failing tests pass |
| 5 Import direction | Fixed | `ml_engine/training/players.py` moved unchanged to `recommendation_engine/training.py`, references updated |
| 6 Prediction test | Fixed | ML tests pass |
| 7, 8 Requirements | Fixed | Both lines changed. A fresh install was not tried |
| 9 GPU PyTorch | Fixed | Installed. The sample clip takes 76 s instead of 13 min 21 s |
| 10 Deep learning models | Fixed | All three trained and in use. 33 tests for `deep_learning`, 27 for `computer_vision` |
| 11 Frontend tests | Fixed | `npm test`: 3 pass |
| 12 "Barca" | Fixed | Answers with Barcelona |
| 13 Model quality label | Fixed | Cluster and outlier counts are no longer called test results |
| 14 Slow first prediction | Fixed | 13.2 s before, 0.15 s after, on a fresh server 28 s after it was up |
| 15 Player profiles | Fixed | Retrained |
| 16 Ruff | Fixed | No errors |
| 17 Two advisories | Open | Checked again with pip-audit: both real, still no fixed release. Neither can be reached: LightGBM's needs a malicious model file and the app accepts none, Pillow's needs `ImageMath`, which is not used |
| 18 Referee in a team | Closed | No longer the case in the sample clip: referee and goalkeeper have no team. Other limits remain, see [MODEL_DOCUMENTATION.md](docs/MODEL_DOCUMENTATION.md#video) |

While fixing issue 14 I broke predictions on the running server for a few minutes (503). Corrected, with a test.

### Found and fixed after the audit

| Problem | Root cause |
|---|---|
| Video distances of short tracks up to 45% too low | Smoothing was one-sided at the ends, and the last steps were not counted. Now within 2% on a drawn clip |
| A moving ball was taken for camera movement | The ball was not masked when the camera was measured |
| A chat answer sometimes stayed hidden although it was stored | The first load of a new conversation overlapped the question and overwrote the refresh |
| Explanations gave a sentence to factors with almost no influence | No minimum size. Now a quarter of the strongest factor |
| Names such as `N''Golo Kanté` and `Stadio Renato Dall''Ara` | Escaped apostrophes in the source data |
| Every outlier scored "100" | A rank was shown as a score. Now a numbered list |
| Names with an accented first letter were sorted after Z | The order followed the language settings of the database |
| Request for a deleted dataset or video (404) | The page asked for the deleted item once more |

## Final run

| Check | Result |
|---|---|
| Python tests | 488 passed, 0 failed (381 at the time of the audit) |
| Frontend | 18 tests passed. Type check, lint and production build clean |
| `scripts/dev.py up` | API, worker and frontend ready after 23 s, all stopped cleanly |
| Browser | Every address shows content. Sign-in, prediction, scouting, report, chat, dataset upload, video, training, model switch and drift check were carried out |

Not tested: the Docker stack with data and models (GitHub Actions starts it empty), a real language model (no key), installation
on another computer.
