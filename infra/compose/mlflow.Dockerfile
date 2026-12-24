# MLflow from PyPI. The official image is on ghcr.io, where an old saved login makes the download fail.
FROM python:3.15-slim-bookworm
RUN pip install --no-cache-dir --disable-pip-version-check mlflow==3.19.0 \
    && useradd --system --uid 10001 --create-home app && mkdir /data && chown app /data
USER 10001
EXPOSE 5000
# The server answers only to these names. Background jobs (automatic judges) stay off: they need another 1.5 GB of memory.
ENV MLFLOW_SERVER_ALLOWED_HOSTS=mlflow:5000,localhost:5000,127.0.0.1:5000 MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false
CMD ["mlflow", "server", "--host", "0.0.0.0", "--port", "5000", "--workers", "1", "--backend-store-uri", "sqlite:////data/mlflow.db", "--artifacts-destination", "/data/artifacts"]
