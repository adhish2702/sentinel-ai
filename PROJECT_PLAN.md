# SENTINEL AI: development plan

## Environment (checked 2026-12-24)

Windows 11, Ryzen 7 7435HS (8 cores), 24 GB RAM, RTX 4060 Laptop 8 GB, 25 GB free disk, Python 3.13, Node 22, PostgreSQL 17.
Docker, WSL distributions, GitHub CLI and an LLM API key are not available, so container builds cannot be verified here.

## Key decisions

| Decision | Reason |
| --- | --- |
| Results from openfootball (5 leagues, up to 17 seasons) | Public domain, and enough history for chronological validation |
| football-data.co.uk rejected | It has richer statistics and odds, but its terms exclude data-training products and scripted use |
| Events from StatsBomb Open Data, four complete 2015/16 leagues | Largest coherent open player dataset: whole leagues, not single clubs |
| Bundesliga events excluded | Only 34 of 306 matches are published, which would bias league comparison |
| Own PostgreSQL cluster on port 5433 | Leaves the machine's existing PostgreSQL service untouched |
| Heavy files in `SENTINEL_RUNTIME_DIR` | The repository sits in OneDrive, which locks and re-uploads databases, weights and videos |
| PyTorch only, no TensorFlow | One deep learning framework is enough |
| No LangChain | The analyst needs a tool loop and one retriever; a small provider interface is easier to test |
| No MediaPipe | Broadcast footage gives players too few pixels for reliable pose estimation |
| Jobs in PostgreSQL with a worker process | Video and training need a durable queue, not another service |

## Team

The ten requested roles run as one architect plus six parallel engineers and a final QA pass. Roles that would edit the same
files are combined: data engineering is done by the architect (everything depends on it), deep learning is combined with
computer vision (they share the GPU). File ownership is in [docs/INTEGRATION_CONTRACTS.md](docs/INTEGRATION_CONTRACTS.md).

## Milestones

1. Foundation: data, schema, contracts.
2. Functional MVP: API, dashboard, matches, players, prediction, comparison, analyst.
3. Advanced ML: model comparison, clustering, similarity, SHAP and LIME, anomaly detection.
4. Deep learning and computer vision.
5. Generative AI.
6. MLOps, CI, Docker, documentation.
7. End-to-end verification and polish.

Progress is tracked in [PROJECT_STATUS.md](PROJECT_STATUS.md).
