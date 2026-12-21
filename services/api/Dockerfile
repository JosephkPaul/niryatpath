# syntax=docker/dockerfile:1
# Build from the repository root: docker build -f services/api/Dockerfile .
ARG PYTHON=3.12-slim-bookworm

FROM python:${PYTHON} AS build
RUN pip install --no-cache-dir --disable-pip-version-check uv==0.14.0
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /repo
# Dependencies change rarely, so they get their own layer. Every member of the workspace has to be known to uv.
COPY pyproject.toml uv.lock ./
COPY packages/tradecore/pyproject.toml packages/tradecore/
COPY services/api/pyproject.toml services/api/
ARG EXTRAS="--extra postgres --extra ollama --extra mlflow"
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package niryat-api ${EXTRAS}
COPY packages/tradecore packages/tradecore
COPY services/api services/api
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package niryat-api ${EXTRAS}
# The search models are part of the image, so a start needs no download.
RUN NIRYAT_MODELS_DIR=/opt/models /opt/venv/bin/niryat download-models && chmod -R a+rX /opt/models

FROM python:${PYTHON}
RUN useradd --system --uid 10001 --create-home app && mkdir -p /var/lib/niryat && chown app /var/lib/niryat
COPY --from=build /opt/venv /opt/venv
COPY --from=build /opt/models /opt/models
COPY data /opt/data
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 \
    TRADECORE_DATA=/opt/data NIRYAT_MODELS_DIR=/opt/models NIRYAT_STATE_DIR=/var/lib/niryat
ARG RELEASE=""
ENV NIRYAT_RELEASE=${RELEASE}
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=6 \
    CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["niryat", "serve", "--host", "0.0.0.0"]
