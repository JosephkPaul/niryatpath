# syntax=docker/dockerfile:1
# Open-source Spark with Delta Lake. Build from the repository root: docker build -f lakehouse/Dockerfile .
FROM python:3.12-slim-bookworm AS spark
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --disable-pip-version-check uv==0.14.0
RUN useradd --uid 10001 --create-home app && mkdir /lake && chown app /lake
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH \
    TRADECORE_DATA=/repo/data PYTHONDONTWRITEBYTECODE=1
WORKDIR /repo
COPY pyproject.toml uv.lock ./
COPY --parents packages/*/pyproject.toml services/*/pyproject.toml lakehouse/pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-workspace --package niryat-lakehouse --extra local
COPY --parents packages/*/src ./
COPY data data
COPY evals/questions.yaml evals/questions.yaml
COPY lakehouse lakehouse
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --package niryat-lakehouse --extra local
USER 10001
# Start once, so that the Delta Lake jars are part of the image and a run needs no internet.
RUN python -c "from pathlib import Path; from niryat_lakehouse.open_source import session; session(Path('/tmp/warm')).stop()"
ENTRYPOINT ["niryat-lakehouse"]

FROM spark AS tests
USER root
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package niryat-lakehouse --extra local --extra test
USER 10001
ENTRYPOINT ["python", "-m", "pytest", "-p", "no:cacheprovider"]
CMD ["-q", "lakehouse/tests"]
