# API

Base address: `http://localhost:8000/api/v1`. The full description with all fields is at <http://localhost:8000/docs>, the
machine-readable one at `/openapi.json`.

## Sign in

```bash
curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" -d '{"email": "you@example.com", "password": "..."}'
```

Send the returned `access_token` with every further call as `Authorization: Bearer <token>`. Only the public endpoints,
sign-up, sign-in and password reset work without it. Media links carry their own signature and expire.

Example:

```bash
curl -s -X POST http://localhost:8000/api/v1/predictions \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"home_team_id": 1, "away_team_id": 12}'
```

## Errors

| Code | Meaning |
| --- | --- |
| 401, 403 | Not signed in, or administrators only |
| 404 | Unknown id |
| 409 | Conflict with the current state |
| 413, 415 | File too large, wrong type |
| 422 | Invalid input. The answer names the fields and never repeats their values |
| 429 | Too many attempts to sign in |
| 503 | The model or component is not available |

## Long tasks

Video analysis, training, imports and drift checks answer at once with a job. Ask `GET /jobs/{job_id}` for its progress.

## Endpoints

### Public

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness; does not touch the database |
| GET | `/public/overview` | Headline numbers for the landing page |
| GET | `/public/phone` | Address for phones in the home network and the Android app on offer, each `null` when there is none |
| GET | `/public/phone/android` | The Android app as a file, `404` before it was built |

### Video

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/media/{token}` | Signed, expiring file link (Range supported) |
| GET | `/videos` | Your videos, newest first, without per-frame data |
| POST | `/videos` | Upload a clip and queue its analysis |
| POST | `/videos/sample` | Analyse the bundled CC BY clip |
| GET | `/videos/{job_id}` | One analysis with its results |
| DELETE | `/videos/{job_id}` | Delete the analysis and all its files |
| POST | `/videos/{job_id}/cancel` | Stop a waiting or running analysis |

### Accounts

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/auth/register` | Create an analyst account |
| POST | `/auth/login` | Exchange email and password for an access token |
| POST | `/auth/forgot-password` | Send a link that sets a new password. 202 with the same answer whether or not the account exists |
| POST | `/auth/reset-password` | Set a new password with the `token` of that link; answers like a sign-in |
| GET | `/auth/me` | The signed-in account |
| PATCH | `/auth/me` | Update the display name or preferences |
| POST | `/auth/change-password` | Change the password; all earlier tokens stop working |

### Reference

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/meta/filters` | Competitions, seasons and the metric catalogue |

### Dashboard

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/dashboard/summary` | Headline numbers for a season |
| GET | `/dashboard/league-comparison` | Goals and results by league |
| GET | `/dashboard/trends` | Goals and results over the seasons |
| GET | `/dashboard/top-players` | Leaders on one metric; rates need 900 minutes |
| GET | `/dashboard/recent-matches` | Latest results |
| GET | `/standings` | League table from results; the latest season by default |

### Teams

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/teams` | Teams, with search |
| GET | `/teams/{team_id}` | Team page; the latest season by default |

### Matches

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/matches` | Matches, newest first |
| GET | `/matches/{match_id}` | One match with shots and figures |

### Players

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/players` | Search and filter players; ids are player seasons |
| GET | `/players/clusters` | Playing-style clusters with their PCA map |
| GET | `/players/hidden-value` | Players with high output for their exposure |
| GET | `/players/compare` | Details of up to five players, in the requested order |
| POST | `/players/rank` | Rank players with your own metric weights |
| GET | `/players/{player_id}` | One player season |
| GET | `/players/{player_id}/similar` | Players with a similar profile |

### Predictions

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/predictions` | Predict a fixture with every trained algorithm |
| POST | `/predictions/explain` | SHAP and LIME explanation of one prediction |
| GET | `/predictions/models` | Held-out metrics of the algorithms and baselines |

### Explanations

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/explain/models` | Models that can be explained |
| GET | `/explain/models/{name}` | Which features drive a model overall |

### Outliers

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/anomalies` | Statistical outliers, most unusual first |

### AI analyst

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/analyst/status` | Which language model is in use, if any |
| GET | `/analyst/sessions` | Your conversations |
| POST | `/analyst/sessions` | Start a conversation |
| GET | `/analyst/sessions/{session_id}` | One conversation with its messages |
| DELETE | `/analyst/sessions/{session_id}` | Delete a conversation |
| POST | `/analyst/sessions/{session_id}/messages` | Ask a question; returns the answer |
| POST | `/players/{player_id}/report` | Write a scouting report |
| POST | `/matches/{match_id}/summary` | Write a match summary |

### Models

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/models` | Model versions |
| POST | `/models/train` | Queue a training pipeline (admin) |
| POST | `/models/{model_id}/activate` | Serve another version (admin) |
| GET | `/experiments` | Recent MLflow runs |

### Monitoring

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/monitoring` | Drift reports and served predictions |
| POST | `/monitoring/drift` | Queue a drift report (admin) |

### Datasets

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/datasets` | Datasets |
| POST | `/datasets` | Upload and validate a CSV file (admin) |
| GET | `/datasets/{dataset_id}` | One dataset with the results of its checks |
| DELETE | `/datasets/{dataset_id}` | Delete an uploaded file (admin); imported matches stay |
| POST | `/datasets/{dataset_id}/ingest` | Queue the import of a validated results file (admin) |

### Jobs

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/jobs` | Your jobs; administrators see everyone's |
| GET | `/jobs/{job_id}` | One job with its progress |
| GET | `/jobs/{job_id}/logs` | Log lines of a job |

### System

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/system/status` | State of the database, worker and GPU |

### Users

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/users` | All accounts (admin) |
| PATCH | `/users/{user_id}` | Change a role or disable an account (admin) |
