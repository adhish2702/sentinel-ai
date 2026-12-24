# syntax=docker/dockerfile:1
# API, worker, migrations and command line tools share this image; only the command differs.
# Build from the repository root: docker build -f docker/backend.Dockerfile .
ARG PYTHON_IMAGE=python:3.12-slim-bookworm

FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM ${PYTHON_IMAGE} AS builder
# cpu, or a CUDA build such as cu130 for a GPU worker
ARG TORCH_BACKEND=cpu
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
COPY requirements.txt docker/requirements-override.txt ./
RUN uv venv /opt/venv
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --python /opt/venv/bin/python --torch-backend "${TORCH_BACKEND}" \
      --override requirements-override.txt -r requirements.txt

FROM ${PYTHON_IMAGE} AS runtime
# libgl1 and libglib2.0-0: opencv-python (required by ultralytics). libgomp1: LightGBM and faiss.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --home-dir /var/lib/sentinel --shell /usr/sbin/nologin sentinel \
    && install -d -o sentinel -g sentinel /var/lib/sentinel /var/lib/sentinel/data /var/lib/sentinel/runtime
COPY --from=builder /opt/venv /opt/venv

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SENTINEL_DATA_DIR=/var/lib/sentinel/data \
    SENTINEL_RUNTIME_DIR=/var/lib/sentinel/runtime \
    HF_HOME=/var/lib/sentinel/runtime/huggingface \
    YOLO_CONFIG_DIR=/var/lib/sentinel/runtime/ultralytics \
    MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app
COPY alembic.ini params.yaml ./
COPY migrations migrations
COPY shared shared
COPY ml_engine ml_engine
COPY recommendation_engine recommendation_engine
COPY deep_learning deep_learning
COPY computer_vision computer_vision
COPY nlp_engine nlp_engine
COPY mlops mlops
COPY backend backend
COPY docker/healthcheck.py docker/healthcheck.py
# The CC BY 4.0 demo clip and its licence. No match or player data belongs in an image.
COPY data/sample data/sample

USER sentinel
VOLUME /var/lib/sentinel
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=4 \
    CMD ["python", "docker/healthcheck.py", "api"]
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
