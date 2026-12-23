FROM python:3.11-slim AS builder
RUN pip install --no-cache-dir uv
WORKDIR /srv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
# Dependencies are copied before the code, so a code change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

# One image, three jobs: the API (default), migrations and the reconciler.
FROM python:3.11-slim
WORKDIR /srv
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=builder /srv/.venv ./.venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
USER app
# uvicorn reads WEB_CONCURRENCY as its number of worker processes.
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1 WEB_CONCURRENCY=4
EXPOSE 8000
# Workers share metrics through files, so that /metrics reports all of them. Files from
# a previous start must go, or old numbers would be counted again.
CMD ["sh", "-c", "export PROMETHEUS_MULTIPROC_DIR=/tmp/metrics && rm -rf $PROMETHEUS_MULTIPROC_DIR && mkdir $PROMETHEUS_MULTIPROC_DIR && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
