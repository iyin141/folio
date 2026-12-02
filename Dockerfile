# syntax=docker/dockerfile:1
# Folio app image. Targets: api, worker. Builds for linux/amd64 and linux/arm64, no apt.
# Offline/flaky network: put pre-downloaded wheels in ./wheelhouse/ (git-ignored, optional);
# pip uses it first via --find-links.

FROM python:3.12-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /src
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
# the glob copes with wheelhouse/ being absent (.dockerignore always matches, so COPY never fails)
COPY .dockerignore wheelhouse* /wheelhouse/
# deps first (cache layer), then the package itself
COPY pyproject.toml README.md ./
COPY folio/__init__.py folio/__init__.py
# EXTRA_PIP: optional extra pins on top of the extras above (normally empty)
ARG EXTRA_PIP=""
# PIP_NO_INDEX=1: install only from ./wheelhouse (no PyPI access during the build); pip reads it from the env
ARG PIP_NO_INDEX=0
RUN pip install --retries 10 --find-links /wheelhouse ".[ingest,eval,galaxy]" $EXTRA_PIP
COPY folio folio
RUN pip install --retries 10 --find-links /wheelhouse --no-deps .

FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH=/opt/venv/bin:$PATH HOME=/home/folio
# APP_UID: match the host user that owns the mounted ~/.claude (its credentials file is mode 600)
ARG APP_UID=1000
RUN useradd --uid ${APP_UID} --create-home --home-dir /home/folio folio
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY alembic.ini ./
COPY migrations migrations
RUN mkdir -p /app/data && chown ${APP_UID}:${APP_UID} /app/data   # named volume inherits this owner
USER ${APP_UID}:${APP_UID}

FROM runtime AS api
EXPOSE 8000
CMD ["uvicorn", "folio.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]

# The pinned Claude CLI, in its own stage so code changes never re-run the npm download (host CLI here: 2.1.305).
FROM node:22-slim AS claude-cli
RUN npm config set fetch-retries 10 && npm install -g @anthropic-ai/claude-code@2.1.305 && claude --version

# Claude (headless `claude -p`) runs here; compose also runs the API from this image, since /ask calls the reader in-process.
FROM runtime AS worker
ARG APP_UID=1000
USER root
COPY --from=claude-cli /usr/local/bin/node /usr/local/bin/node
COPY --from=claude-cli /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe /usr/local/bin/claude && claude --version
USER ${APP_UID}:${APP_UID}
ENV CLAUDE_CONFIG_DIR=/home/folio/.claude
CMD ["celery", "-A", "folio.worker", "worker", "-Q", "ingest,embed,eval,uploads", "--concurrency", "2", "--loglevel", "INFO", "-B", "-s", "/tmp/celerybeat-schedule"]
