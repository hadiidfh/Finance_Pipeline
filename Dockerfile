# One image for every environment: Python, Java, Spark, Delta Lake and the pipeline code.
# Stages: "pipeline" runs the pipeline, "test" adds the tools for the tests.

FROM eclipse-temurin:17-jre-jammy AS java

FROM python:3.12-slim-bookworm AS pipeline
ENV JAVA_HOME=/opt/java/openjdk \
    CRP_ROOT=/app \
    CRP_HOME=/srv/crp \
    CRP_JARS_DIR=/opt/crp-jars \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
COPY --from=java /opt/java/openjdk /opt/java/openjdk
# procps gives ps, which the start script of Spark calls.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends procps \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 crp \
    && useradd --uid 10001 --gid crp --create-home crp \
    && install --directory --owner=crp --group=crp /srv/crp /app
WORKDIR /app
# The slow parts come first, so a change in the code does not repeat them. Nothing is downloaded during a run.
COPY tools/get_jars.py tools/jars.sha256 tools/
RUN python tools/get_jars.py
COPY constraints.txt ./
RUN pip install --no-cache-dir --constraint constraints.txt confluent-kafka pyarrow pyspark PyYAML
COPY . .
ARG CRP_VERSION=dev
ENV CRP_VERSION=$CRP_VERSION
USER crp
CMD ["python", "-m", "crp", "--help"]

FROM pipeline AS test
USER root
RUN apt-get update \
    && apt-get install --yes --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --constraint constraints.txt pytest ruff sqlfluff
USER crp
