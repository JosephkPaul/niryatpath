# syntax=docker/dockerfile:1
# One recipe for every Python service. Build from the repository root and choose a target, for example:
#   docker build -f services/python.Dockerfile --target api .
#   docker build -f services/python.Dockerfile --target office --build-arg PACKAGE=niryat-office --build-arg EXTRAS= .
FROM python:3.12-slim-bookworm AS build
RUN pip install --no-cache-dir --disable-pip-version-check uv==0.14.0
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_PROJECT_ENVIRONMENT=/opt/venv
ENV PATH=/opt/venv/bin:$PATH
WORKDIR /repo
ARG PACKAGE=niryat-api
ARG EXTRAS="--extra postgres --extra ollama --extra mlflow"
# Dependencies change rarely, so they get their own layer. uv has to know every member of the workspace.
COPY pyproject.toml uv.lock ./
COPY --parents packages/*/pyproject.toml services/*/pyproject.toml lakehouse/pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package ${PACKAGE} ${EXTRAS}
COPY --parents packages/*/src services/*/src ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package ${PACKAGE} ${EXTRAS}

# The search models are part of the image, so a start needs no download.
FROM build AS models
RUN NIRYAT_MODELS_DIR=/opt/models niryat download-models && chmod -R a+rX /opt/models

FROM python:3.12-slim-bookworm AS runtime
RUN useradd --system --uid 10001 --create-home app && mkdir -p /var/lib/niryat && chown app /var/lib/niryat
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

FROM runtime AS office
RUN OFFICE_SECRET_KEY=build OFFICE_STATIC_ROOT=/opt/static niryat-office collectstatic --noinput
ENV OFFICE_STATIC_ROOT=/opt/static
USER 10001
EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
    CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8090/healthz', timeout=2)"]
CMD ["sh", "-c", "niryat-office migrate --noinput && exec gunicorn niryat_office.wsgi --bind 0.0.0.0:8090 --workers 2 --worker-tmp-dir /dev/shm --no-control-socket"]

FROM runtime AS with-data
COPY --from=models /opt/models /opt/models
COPY data /opt/data
ENV HF_HUB_OFFLINE=1 TRADECORE_DATA=/opt/data NIRYAT_MODELS_DIR=/opt/models NIRYAT_STATE_DIR=/var/lib/niryat
ARG RELEASE=""
ENV NIRYAT_RELEASE=${RELEASE}
USER 10001

# The API and the tasks for AWS Lambda, for example:
#   docker build -f services/python.Dockerfile --target lambda --build-arg EXTRAS="--extra postgres --extra aws" .
# The adapter translates between the events of Lambda and normal web requests, so our program stays the same. Lambda
# allows writing only in /tmp, and overrides the command for the function that runs the tasks.
FROM with-data AS lambda
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0 /lambda-adapter /opt/extensions/lambda-adapter
ENV AWS_LWA_PORT=8000 AWS_LWA_READINESS_CHECK_PATH=/healthz HOME=/tmp NIRYAT_STATE_DIR=/tmp/niryat \
    CREWAI_STORAGE_DIR=/tmp/crewai NIRYAT_ENVIRONMENT=cloud NIRYAT_LOG_JSON=true NIRYAT_INDEX_BACKEND=pgvector \
    NIRYAT_MIGRATE_ON_START=false NIRYAT_RUN_WORKER=false
CMD ["niryat", "serve"]

# For tests on a laptop: Amazon's emulator plays the Lambda service (infra/aws/local).
FROM lambda AS lambda-local
COPY --from=public.ecr.aws/lambda/java:21 /usr/local/bin/aws-lambda-rie /usr/local/bin/aws-lambda-rie
ENTRYPOINT ["/usr/local/bin/aws-lambda-rie"]

FROM with-data AS console
COPY evals/reports /opt/evals
ENV NIRYAT_EVALS_DIR=/opt/evals
EXPOSE 8501
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
    CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=2)"]
CMD ["niryat-console", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]

FROM with-data AS api
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=6 \
    CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["niryat", "serve", "--host", "0.0.0.0"]

# The live version on Render (render.yaml): 512 MB of memory and a tenth of a processor. So the search models stay at
# Cloudflare, "niryat prepare" runs elsewhere, and nothing is loaded that nobody uses there. This has to be the last target,
# because Render always builds that one.
FROM runtime AS live
COPY data /opt/data
ENV TRADECORE_DATA=/opt/data NIRYAT_STATE_DIR=/var/lib/niryat NIRYAT_ENVIRONMENT=cloud NIRYAT_LOG_JSON=true \
    NIRYAT_INDEX_BACKEND=pgvector NIRYAT_EMBEDDER=cloudflare NIRYAT_RERANK=false NIRYAT_SEARCH_LIBRARY=false \
    NIRYAT_MIGRATE_ON_START=false NIRYAT_SERVE_MCP=false NIRYAT_ALLOW_SIGNUP=false NIRYAT_DATABASE_POOL_SIZE=3 PORT=8000
USER 10001
CMD ["sh", "-c", "exec niryat serve --host 0.0.0.0 --port \"$PORT\""]
