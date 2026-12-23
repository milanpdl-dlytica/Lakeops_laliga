# syntax=docker/dockerfile:1.7
#
# LakehouseOps Spark runtime image (see documentation/adr/0004-version-matrix.md).
#
#   official apache/spark 4.1.3 (Scala 2.13, Java 17, Ubuntu 22.04, Python 3.10)
#   + Python 3.12   -> must equal the project's Python minor on driver AND executors
#   + Iceberg 1.12.0 Spark runtime + AWS bundle (S3FileIO), checksum-verified at build time
#   + lakehouseops platform library in /opt/venv, installed from uv.lock (ADR-0007)
#
# Build context is the REPOSITORY ROOT (see /.dockerignore):
#   docker build -f infra/docker/spark/Dockerfile .
#
# Contains software only. Environment-specific settings (master URL, catalog URI) are
# mounted as spark-defaults.conf by the deployment (Compose now, Kubernetes later).

FROM ghcr.io/astral-sh/uv:0.13.10 AS uv

FROM apache/spark:4.1.3-scala2.13-java17-python3-ubuntu

ARG PYTHON_VERSION=3.12.16

USER root

# --- Python 3.12 (python-build-standalone via uv; no PPA, reproducible patch version)
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv python install "${PYTHON_VERSION}" \
 && ln -s "$(uv python find "${PYTHON_VERSION}")" /usr/local/bin/python3.12 \
 && /usr/local/bin/python3.12 --version

# --- Iceberg jars: pinned version + SHA-256 (verified against Maven Central SHA-1)
ADD --checksum=sha256:3123c3798af642dd537230923548e013ef41cc28b6626e5225808cf5670a0f82 \
    https://repo1.maven.org/maven2/org/apache/iceberg/iceberg-spark-runtime-4.1_2.13/1.12.0/iceberg-spark-runtime-4.1_2.13-1.12.0.jar \
    /opt/spark/jars/
ADD --checksum=sha256:dd7e49ffa4ac9b215bed846581991259e3aec9bb2fa08d6cec029c46cd66d957 \
    https://repo1.maven.org/maven2/org/apache/iceberg/iceberg-aws-bundle/1.12.0/iceberg-aws-bundle-1.12.0.jar \
    /opt/spark/jars/
RUN chmod 0644 /opt/spark/jars/iceberg-*.jar \
 && mkdir -p /opt/spark/work /opt/spark/logs \
 && chown -R spark:spark /opt/spark/work /opt/spark/logs

# --- platform library: locked dependencies first (cached layer), then our code.
# A venv, because the uv-managed interpreter is EXTERNALLY-MANAGED (PEP 668).
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/local/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
WORKDIR /tmp/build
COPY pyproject.toml uv.lock ./
COPY simulator/pyproject.toml simulator/pyproject.toml
COPY lakehouse/pyproject.toml lakehouse/pyproject.toml
RUN uv sync --frozen --no-dev --package lakehouseops --no-install-workspace
COPY lakehouse/src lakehouse/src
RUN uv sync --frozen --no-dev --package lakehouseops --no-editable \
 && /opt/venv/bin/python -c "import lakehouseops; print('lakehouseops', lakehouseops.__version__)" \
 && rm -rf /tmp/build

# job launcher + table configs baked in (immutable image; Compose may mount configs over it)
COPY lakehouse/spark_entrypoint.py /opt/lakehouse/jobs/spark_entrypoint.py
COPY conf/tables /opt/lakehouse/conf/tables

# Driver and executors use the same interpreter (the venv). PYTHONPATH lets plain `python`
# import pyspark too (spark-submit adds it by itself).
ENV PYSPARK_PYTHON=/opt/venv/bin/python \
    PYSPARK_DRIVER_PYTHON=/opt/venv/bin/python \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/opt/spark/python/lib/pyspark.zip:/opt/spark/python/lib/py4j-0.10.9.9-src.zip \
    LAKEHOUSE_TABLE_CONFIG_DIR=/opt/lakehouse/conf/tables

USER spark
WORKDIR /opt/spark/work
