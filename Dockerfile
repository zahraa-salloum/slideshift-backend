# syntax=docker/dockerfile:1.7
# Multi stage build. Dependencies are installed with uv into a virtualenv, then copied into
# slim runtime images that run as an unprivileged user.
#
#   api     the HTTP API (default target)
#   worker  the run worker: also needs a headless browser for the layout check and
#           LibreOffice to turn PowerPoint decks into slide images

FROM python:3.11-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.10.12 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.11-slim AS base
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Refresh the runtime library and remove build tools shipped by the base image.
# The app and worker use only the locked virtual environment copied from build.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade libzstd1 \
    && rm -rf /var/lib/apt/lists/* \
    && /usr/local/bin/python -m pip uninstall -y setuptools wheel
RUN groupadd --system app && useradd --system --gid app --create-home app
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY --chown=app:app app ./app
COPY --chown=app:app pipeline ./pipeline
COPY --chown=app:app providers.json palettes.json alembic.ini ./
COPY --chown=app:app alembic ./alembic
# Decks and runs are written here (a volume shared by the API and the worker).
RUN mkdir -p /app/data && chown app:app /app/data

FROM base AS worker
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-impress fonts-dejavu ffmpeg \
    && playwright install --with-deps chromium \
    && chmod -R a+rX /opt/browsers \
    && rm -rf /var/lib/apt/lists/*
USER app
CMD ["python", "-m", "app.worker"]

FROM base AS api
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')"
# Migrations run first, then the API. --proxy-headers so rate limits see real client IPs.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
