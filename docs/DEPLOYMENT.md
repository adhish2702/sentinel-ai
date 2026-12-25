# Deployment

| Option | Use it for |
| --- | --- |
| [Local](#local) | Development, demos, training on your own GPU |
| [Docker Compose](#docker-compose) | One server, or one low-cost cloud machine |
| [AWS](#aws-reference-architecture) | Several users, managed database, GPU worker on demand |

**Tested only in part.** The machine this project was built on has no Docker. GitHub Actions builds both images, starts the whole
Compose stack and calls it, but without data or trained models.
[What has not been tested](#what-has-not-been-tested) lists the rest.

## Data licence comes first

StatsBomb Open Data is for non-commercial research and analysis, and **must not be redistributed** (see [DATASETS.md](DATASETS.md)).

- Never bake it into an image. `.dockerignore` is an allow list that leaves out `data/raw` and `data/processed`, and CI checks the image.
- Never commit it, and never push it to a public DVC remote or a public bucket. This includes the parquet files.
- Database dumps and trained models contain or derive from it. Keep them private as well.
- A public or commercial deployment needs its own licence check. Published analysis must credit StatsBomb with its logo.

Each installation therefore downloads the data itself. The openfootball results are public domain and have no such limits.

## Local

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1     # Windows
```
```bash
scripts/setup.sh                                               # Linux, macOS
```

Setup creates the virtual environment in the runtime directory (default `~/.sentinel-ai`), installs the packages and writes
`.env` with generated secrets. It never changes an existing `.env`. The administrator login is in that file. Then, with the
Python of that environment:

```bash
python scripts/dev.py db init          # PostgreSQL cluster in the runtime directory, port 5433
python -m alembic upgrade head
python -m ml_engine.data.download      # public data, resumable
python -m ml_engine.data.ingest
python -m mlops.train --pipeline all
python -m nlp_engine.retrieval.index   # document index of the football analyst
python scripts/dev.py                  # API, worker and frontend until Ctrl+C
```

| Script | Purpose |
| --- | --- |
| `scripts/dev.py` | Starts database, migrations, API, worker and frontend, and stops only what it started. `status` and `db start\|stop` also exist |
| `scripts/check.py` | Lint, type check and fast tests at the same time, with one summary |
| `scripts/backup_db.py` | Database dump into `<runtime dir>/backups` |

`db init` needs the PostgreSQL 17 programs. Set `PG_BIN` if they are in an unusual folder. To use your own server instead,
change `SENTINEL_DATABASE_URL` and skip `db init`.

## Docker Compose

Needs Docker with Compose v2.

```bash
python3 scripts/create_env.py          # .env with generated secrets, standard library only
docker compose up -d --build           # http://localhost:8080
```

The `migrate` service creates the schema and exits. The application now runs without data. Load it and train once:

```bash
docker compose run --rm worker python -m ml_engine.data.download
docker compose run --rm worker python -m ml_engine.data.ingest
docker compose run --rm worker python -m mlops.train --pipeline all
docker compose run --rm worker python -m nlp_engine.retrieval.index
docker compose restart backend
```

Everything is stored in named volumes, so this is not repeated after an update. Later training runs can be started by an
administrator on the Models page.

| Service | Role | Published on |
| --- | --- | --- |
| `frontend` | nginx: built React app, forwards `/api` | `127.0.0.1:8080` |
| `backend` | FastAPI | internal only |
| `worker` | Video, training, ingestion and drift jobs. Same image as `backend` | none |
| `migrate` | `alembic upgrade head`, then exits | none |
| `postgres` | PostgreSQL 17 | internal only |
| `mlflow` (profile `mlflow`) | Experiment browser, without a login | `127.0.0.1:5000` |
| `object-storage` (profile `object-storage`) | S3-compatible Versity Gateway | `127.0.0.1:7070` |

- **Updating:** `git pull`, back up, `docker compose up -d --build`. Migrations run before the new API starts.
- **Opening it to a network:** put a TLS proxy such as Caddy or a load balancer in front of port 8080. Without TLS, passwords
  and tokens travel in clear text. nginx passes the address of its direct client to the rate limiter, so behind another proxy
  add nginx's `set_real_ip_from` and `real_ip_header` for that proxy, otherwise all users share one limit.
- **GPU worker:** install the NVIDIA Container Toolkit, then
  `TORCH_BACKEND=cu130 docker compose -f docker-compose.yml -f docker/compose.gpu.yml up -d --build`.
- **Local language model:** set `SENTINEL_LLM_PROVIDER=openai_compatible` and
  `SENTINEL_OPENAI_BASE_URL=http://host.docker.internal:11434/v1` for Ollama on the same machine.
- **Upload limit:** `client_max_body_size` in `docker/nginx.conf.template` must stay above `SENTINEL_MAX_VIDEO_UPLOAD_MB`.

## Environment variables

`.env.example` lists the settings with their defaults, `shared/config.py` and `backend/core/config.py` define them.
These matter in a deployment:

| Variable | Note |
| --- | --- |
| `SENTINEL_JWT_SECRET` | Required, 32 characters or more. A new value signs everyone out |
| `SENTINEL_ADMIN_EMAIL`, `SENTINEL_ADMIN_PASSWORD` | Create the first administrator |
| `POSTGRES_PASSWORD` | Compose only. Letters, digits, `-` and `_`, because it becomes part of a URL. Changing it later also needs `ALTER ROLE` |
| `SENTINEL_DATABASE_URL` | Set by Compose. Elsewhere `postgresql+psycopg://user:password@host:5432/sentinel` |
| `SENTINEL_ENVIRONMENT` | `production` switches off `/docs` and `/openapi.json` |
| `SENTINEL_ALLOW_REGISTRATION` | `false` closes self-registration. Compose uses `false` unless `.env` says otherwise |
| `SENTINEL_SMTP_HOST`, `_PORT`, `_SECURITY`, `_USERNAME`, `_PASSWORD`, `_FROM` | Mail server for password resets. Without a host, each message is a file in `SENTINEL_RUNTIME_DIR/outbox` |
| `SENTINEL_PUBLIC_URL` | Address that people open, used for the links in mails. Set it when the site has its own name |
| `SENTINEL_DATA_DIR`, `SENTINEL_RUNTIME_DIR` | Must be storage that the API and the worker share |
| `SENTINEL_ANTHROPIC_API_KEY` or `SENTINEL_OPENAI_*` | Optional. Without them the analyst answers from templates and says so |
| `FORWARDED_ALLOW_IPS` | uvicorn trusts the client address from these proxies. `*` only if the API port is not reachable directly |
| `TORCH_BACKEND`, `SENTINEL_HTTP_PORT`, `SENTINEL_IMAGE_TAG` | Compose: PyTorch build, published port, image tag |

## Data versions, pipeline and registry

`dvc.yaml` describes the path from download to trained models. `dvc dag` draws it, `dvc status` shows what is outdated and
`dvc repro` runs it.

| Question | Answered by |
| --- | --- |
| Which files did this commit use? | DVC: `dvc.lock` holds the hashes of `data/raw/openfootball` and `data/processed` |
| Which raw event files? | `data/raw/manifest.json` (SHA-256 per file). The events live in the runtime directory, outside the repository |
| Which model is live? | The PostgreSQL table `model_versions`, nothing else |
| How did past runs perform? | MLflow, and `mlops/metrics/*.json` for `dvc metrics show` and `dvc metrics diff` |

DVC cannot see the database or the model files. Three consequences:

- `dvc checkout` restores the parquet files but not the database. Run `python -m ml_engine.data.ingest` afterwards.
- `dvc repro` registers and **activates** new model versions. It is a training run, not a dry check: use `dvc repro --dry` for that.
- Training from the Models page or with `python -m mlops.train` does not update `dvc.lock`, so `dvc status` keeps showing
  those stages as changed.

The cache location is personal: `dvc config --local cache.dir <runtime dir>/dvc-cache` keeps it out of a synced folder.

### DVC remote on S3-compatible storage

No remote is configured. To share data inside a team that has accepted the StatsBomb terms, use a **private** bucket:

```bash
uv pip install dvc-s3
dvc remote add --default storage s3://YOUR-PRIVATE-BUCKET/dvc
dvc remote modify storage endpointurl http://localhost:7070      # leave out for AWS
dvc remote modify --local storage access_key_id YOUR_KEY         # --local keeps it out of git
dvc remote modify --local storage secret_access_key YOUR_SECRET
dvc push
```

The `object-storage` profile offers such a server locally. Set `SENTINEL_S3_ACCESS_KEY` and `SENTINEL_S3_SECRET_KEY` first. It uses
Versity Gateway because the official MinIO images are no longer published. The application itself does not use object storage:
uploads, videos and models are files in the runtime directory.

## Backups

| What | How | Restorable without a backup? |
| --- | --- | --- |
| Database | `python scripts/backup_db.py` | Match data yes, accounts, chats and prediction logs no |
| Model files, MLflow store | Copy `<runtime dir>/models`, `mlflow.db` and `mlartifacts` | By training again |
| Uploaded videos | Copy `<runtime dir>/storage` | No |
| `.env` | Password manager or secret store | No |

In Compose:

```bash
docker compose exec -T postgres pg_dump -U sentinel --format=custom sentinel > sentinel.dump
```

Restore into an **empty** database, then try it out before you need it:

```bash
createdb --host localhost --port 5433 --username sentinel sentinel_restore
pg_restore --host localhost --port 5433 --username sentinel --no-owner --exit-on-error --dbname sentinel_restore sentinel.dump
```

Dumps contain e-mail addresses, password hashes and StatsBomb data: encrypt them and keep them private. The `model_versions`
table points to files, so back up the database and `models/` together.

## Rolling back

**A model version.** Models page, choose the earlier version, *Activate*, or `POST /api/v1/models/{id}/activate` as administrator.
It takes effect on the next request, and nothing is retrained. It fails with 409 if the files of that version are gone. Two limits: tables
filled during training (`player_profiles`, `anomalies`) keep the output of the last run, so after rolling back a player or
anomaly model run that pipeline again if the stored results matter, and a run started later activates its new version again.

**The application.** Deploy the previous image tag (`SENTINEL_IMAGE_TAG`) or commit. If the release changed the schema, restore
the backup made before it: `alembic downgrade` can lose data.

## Monitoring

- **Health:** `GET /api/v1/health` for load balancers. The worker's container check looks for its named database connection, so with
  several workers it reports that at least one is alive.
- **Logs:** JSON lines on standard output with a request id that is also sent as `X-Request-ID`.
- **Jobs:** the System page and the `jobs` table show queued, running and failed work with the reason.
- **Model quality:** the Monitoring page compares monthly log loss with a baseline.
- **Data drift:** `python -m mlops.drift`, or *Run drift report* as administrator. Reports are saved as JSON and HTML in
  `<runtime dir>/reports/drift`. Periods and thresholds are in `params.yaml`.

Reading the drift report: it compares 2017/18 to 2021/22 with 2025/26 onward. Match results and the inputs of the match model
are shown separately. Some inputs move for harmless reasons. *Matches played this season* and *matches in the last 30 days* depend on
how much of the current season is included, and the *League* rates are averages over 380 matches, so they vary little and small
changes look large relative to that. Drift is a reason to check the log loss, not proof that a model got worse.

The statistics are the ones Evidently uses by default (normalised Wasserstein and Jensen-Shannon distance, threshold 0.1), computed
with scipy. Evidently 0.7.23 cannot be imported next to pandas 3 because it needs `infer_dtype_from_object`, which pandas removed.

## AWS reference architecture

A design, not a tested deployment. The repository contains no infrastructure code for it.

```mermaid
flowchart LR
  U[Browser] --> CF[CloudFront]
  CF --> S3F[S3: built frontend]
  CF -- /api --> ALB[Application Load Balancer]
  ALB --> API[ECS Fargate: backend]
  API --> RDS[(RDS PostgreSQL)]
  API --> EFS[(EFS: runtime directory)]
  WK[ECS on EC2 GPU: worker] --> RDS
  WK --> EFS
  SM[Secrets Manager] -.-> API
  SM -.-> WK
  S3B[S3, private: backups, DVC remote]
```

| Part | Choice | Reason |
| --- | --- | --- |
| API | ECS Fargate, two tasks | No servers to patch. The API needs no GPU |
| Worker | ECS on a GPU EC2 instance, scaled between 0 and 1 by the number of queued jobs | Fargate has no GPUs. Video and training are rare and heavy |
| Files | EFS mounted at `/var/lib/sentinel` in both | API and worker exchange uploads, media and models through files |
| Database | RDS for PostgreSQL 17, private subnets, automated backups | |
| Frontend | Private S3 bucket behind CloudFront, `/api/*` routed to the load balancer | One origin, so no CORS |
| Secrets | Secrets Manager, injected as environment variables into the task | |
| Migrations | One-off ECS task with `python -m alembic upgrade head` before each release | |
| Images | Private ECR repositories, pushed by GitHub Actions through OIDC, without stored keys | |

Points that are easy to miss:

- Raise the idle timeout of the load balancer and check CloudFront's request and response limits for 500 MB uploads and long
  analyst answers.
- A client-side route has no file in S3. Rewrite paths without an extension to `/index.html` in a CloudFront function, for the default
  behaviour only, so that API errors stay API errors.
- Do not keep MLflow's SQLite file on EFS with several writers. Point `SENTINEL_MLFLOW_TRACKING_URI` to an MLflow server.
- Rate limits are counted per API process, so two tasks allow twice as much.
- Only the load balancer's security group may reach the tasks, and only the tasks may reach the database and EFS.

### Low-cost option for a student project

One EC2 instance running the Compose file, with a persistent EBS volume. No load balancer, NAT gateway, RDS or EFS, which are the
parts that cost money even when nobody uses them.

- Train on your own machine, then copy the database dump and `<runtime dir>/models` to the server. It then needs no GPU.
- Stop the instance when it is not needed. Storage is still billed.
- Reach it through an SSM Session Manager port forward to `127.0.0.1:8080`. No open ports and no certificate are needed, and the
  event data stays private.
- Set an AWS Budgets alert before starting anything, and check current prices in the AWS Pricing Calculator.

PyTorch and the models need memory. Memory use has not been measured in containers, so watch `docker stats` before choosing a
smaller instance.

## Continuous integration

`.github/workflows/ci.yml` runs on pushes to `main` and on pull requests, with separate jobs for lint, Python tests against PostgreSQL,
frontend lint, types, tests and build, and the images. The image job builds both, starts the Compose stack and requests the
frontend, a client-side route and the API. The dependency audit reports but never blocks. `ml-tests.yml` runs the slow tests on demand.
CI has no match data, so tests use synthetic or seeded rows. No workflow publishes images.

## What has not been tested

- The containers with data loaded and models trained, video analysis in a container, and the Compose profiles
- The GPU override and the CUDA image
- `scripts/setup.sh` on Linux or macOS (it ran in Git Bash on Windows)
- The GitHub workflow for slow tests
- The object storage service and a DVC remote
- Everything in the AWS section
