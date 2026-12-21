# MLflow from PyPI. The official image is on ghcr.io, where an old saved login makes the download fail.
FROM python:3.12-slim-bookworm
RUN pip install --no-cache-dir --disable-pip-version-check mlflow==3.19.0 \
    && useradd --system --uid 10001 --create-home app && mkdir /data && chown app /data
USER 10001
EXPOSE 5000
CMD ["mlflow", "server", "--host", "0.0.0.0", "--port", "5000", "--workers", "1", "--backend-store-uri", "sqlite:////data/mlflow.db", "--artifacts-destination", "/data/artifacts"]
