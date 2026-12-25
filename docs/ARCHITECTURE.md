# Architecture

SENTINEL AI is a modular monolith: one repository, one database, one API process and one worker process.

```mermaid
flowchart LR
  subgraph Sources
    OF[openfootball results]
    SB[StatsBomb events]
    UP[Admin CSV upload]
    VID[Video upload]
  end
  subgraph Pipeline
    ING[ml_engine.data<br/>validate, link, derive]
    TR[mlops.train<br/>ml_engine, deep_learning]
  end
  PG[(PostgreSQL)]
  PQ[(Parquet snapshots<br/>tracked by DVC)]
  RT[(Runtime directory<br/>model files, FAISS index, media)]
  ML[(MLflow store)]
  API[FastAPI backend]
  WK[Worker]
  WEB[React frontend]
  LLM[LLM provider<br/>optional]

  OF --> ING
  SB --> ING
  UP --> API --> ING
  ING --> PG
  ING --> PQ --> TR
  TR --> RT
  TR --> ML
  TR --> PG
  VID --> API
  API -- jobs table --> WK
  WK --> TR
  WK -- YOLO and ByteTrack --> RT
  PG --> API
  RT --> API
  API <--> LLM
  API --> WEB
```

## Packages

| Package | Responsibility | Depends on |
| --- | --- | --- |
| `shared` | Settings, ORM models, sessions, model registry, MLflow wrapper | nothing internal |
| `ml_engine` | Ingestion, features, match, xG and player models, SHAP and LIME, anomalies | `shared` |
| `recommendation_engine` | Similarity, ranking, hidden-value index | `shared`, `ml_engine` metrics |
| `deep_learning` | Form-sequence RNN, touch-map CNN, player-match autoencoder | `shared` |
| `computer_vision` | Detection, tracking, team assignment, heatmaps, annotated video | `shared` |
| `nlp_engine` | Query tools, embeddings, retrieval, providers, analyst, reports | `shared`, public functions of the engines |
| `mlops` | Training orchestration, experiment listing, drift | engines |
| `backend` | HTTP, authentication, jobs, uploads, media | everything above, imported lazily |
| `frontend` | React application | HTTP only |

The direction is enforced by a test, `tests/unit/test_architecture.py`.

## Decisions

**PostgreSQL is the system of record; parquet is the training input.** Training reads immutable snapshots with a content hash, so
a model can be traced to its data. Serving reads the database.

**A jobs table instead of a message broker.** Video analysis and training are minutes long and few. `SELECT ... FOR UPDATE
SKIP LOCKED` gives safe claiming, retries and history without another service to run. Move to a broker when several
machines must process video at high volume.

**The registry owns activation, MLflow owns history.** `model_versions` decides what is served, exactly one active version
per model name, and rollback is one click. MLflow keeps every run for comparison.

**Numbers come from queries, words come from language models.** The analyst can only call typed, read-only functions. A check
verifies that numbers in generated text occur in its sources. Without an LLM the same tools feed a deterministic writer, and the
UI labels that mode.

**No LangChain, no TensorFlow.** One retriever and one bounded tool loop do not justify an orchestration framework, and one deep
learning framework is enough.

**One worker image, one API image.** The API imports heavy engines lazily, so it starts quickly and works without a GPU.

## Request paths

- *Prediction*: API -> cached team state -> features -> calibrated model -> SHAP on request -> `prediction_logs`.
- *Video*: upload is validated and stored under a random name -> job row -> worker decodes, detects, tracks and annotates -> JSON
  result plus media served through signed, expiring URLs with range support.
- *Analyst*: question -> entity and intent resolution or LLM tool loop -> queries and hybrid retrieval -> cited answer.

## Security

- Argon2id password hashes, short HS256 tokens, role read from the database on each request, rate-limited sign in.
- Password reset links are signed, work once and expire after 30 minutes. The answer is the same for unknown addresses.
- Administrators only: dataset upload and ingestion, training, model activation, user management, drift runs.
- Uploads are size-limited while streaming, checked by content, and stored under server-generated names.
- No pickle or parquet uploads. Model files are read only from the runtime directory that the application itself writes.
- Retrieved passages and user text are data to the language model; its tools cannot write.

## Scaling path

Single host (today) -> containers with a managed database and S3-compatible storage -> a GPU worker group scaled on queue depth.
See [DEPLOYMENT.md](DEPLOYMENT.md).
