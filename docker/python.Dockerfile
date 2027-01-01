# One image for the API, worker, and `tarn` CLI. Compose picks the command.
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# Rasterio's bundled GDAL needs this system library.
RUN apt-get update && apt-get install --yes --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home tarn && install -d -o tarn -g tarn /app
WORKDIR /app
USER tarn

# Install third-party packages first, so code changes don't reinstall them.
COPY --chown=tarn:tarn pyproject.toml uv.lock ./
COPY --chown=tarn:tarn apps/api/pyproject.toml apps/api/
COPY --chown=tarn:tarn apps/worker/pyproject.toml apps/worker/
COPY --chown=tarn:tarn db/pyproject.toml db/
COPY --chown=tarn:tarn packages/data/pyproject.toml packages/data/
COPY --chown=tarn:tarn packages/ponds/pyproject.toml packages/ponds/
COPY --chown=tarn:tarn packages/roads/pyproject.toml packages/roads/
COPY --chown=tarn:tarn packages/terrain/pyproject.toml packages/terrain/
RUN uv sync --locked --no-dev --no-install-workspace

# Set by docker-compose.gpu.yml. Both versions of ONNX Runtime use the same folder, so swap them.
ARG GPU=
RUN if [ -n "$GPU" ]; then \
        version=$(uv pip show onnxruntime | sed -n 's/^Version: //p') \
        && uv pip uninstall onnxruntime \
        && uv pip install --no-cache "onnxruntime-gpu[cuda,cudnn]==$version"; \
    fi

COPY --chown=tarn:tarn apps/api apps/api
COPY --chown=tarn:tarn apps/worker apps/worker
COPY --chown=tarn:tarn db db
COPY --chown=tarn:tarn packages/data packages/data
COPY --chown=tarn:tarn packages/ponds packages/ponds
COPY --chown=tarn:tarn packages/roads packages/roads
COPY --chown=tarn:tarn packages/terrain packages/terrain
RUN uv sync --locked --no-dev ${GPU:+--inexact --no-install-package onnxruntime}
