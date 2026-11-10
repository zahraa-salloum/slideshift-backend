# SlideShift backend

The API behind SlideShift. It turns outdated lecture slides into clean slides and interactive lectures. Built with FastAPI, SQLAlchemy 2 (async), PostgreSQL and Alembic.

Course 503N / 798S Agentic Systems, Fall 2026. Zahraa Salloum and Razan Al Moughrabi.

## Run it

You need Python 3.11, [uv](https://docs.astral.sh/uv/) and Docker Desktop.

```bash
cp .env.example .env
```

Fill in `SLIDESHIFT_JWT_SECRET` (the file shows how to generate one). Then:

```bash
docker compose up -d db
```

```bash
uv sync
```

```bash
uv run alembic upgrade head
```

```bash
uv run python -m scripts.seed
```

```bash
uv run uvicorn app.main:app --reload --port 8000
```

The seed script creates `demo@example.com` with three courses and twelve projects from the Figma design, and prints its password once (or uses `SLIDESHIFT_DEMO_PASSWORD`).

API docs: http://localhost:8000/docs (development only, turned off in production).

To run the API in a container too: `docker compose up --build`.

## Check it

```bash
uv run pytest --cov
```

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy app
```

```bash
uv run pip-audit
```

Tests use SQLite through the same models, so they need no database, network, mail or model call. CI also runs every migration up and down on a real PostgreSQL.

## Layout

```
app/
  main.py            app factory: middleware, error handlers, routers
  core/              config, security (passwords, tokens), errors, logging, middleware, rate limits
  db/                engine, session, declarative base and shared column types
  models/            SQLAlchemy tables (users, tokens, courses, projects, usage)
  schemas/           Pydantic request and response models, the API contract
  services/          business logic, one class per area, no HTTP in here
  api/v1/            thin routers: validate, call a service, return a schema
alembic/             migrations
scripts/seed.py      demo data for development
tests/               API, security and migration tests
```

Rule of thumb: routers stay thin, services hold the logic, schemas are the contract with the frontend.

## Security

* **Passwords** are hashed with Argon2id and upgraded automatically when the parameters change. Login spends the same time on unknown emails, and the error never says which part was wrong.
* **Sessions.** A short access token (15 minutes, JWT with issuer, audience, type and version) is kept in memory by the web app. The refresh token is a random string in an HttpOnly, SameSite=Strict cookie limited to `/api/v1/auth`. Only its SHA 256 hash is stored.
* **Rotation and theft detection.** Every refresh replaces the token. If an old token comes back, the whole login family is revoked. Two tabs refreshing at the same moment get a short grace window instead.
* **Password change or reset** ends every session at once (token version and refresh revocation).
* **Reset links** are single use, expire after 30 minutes, are sent in the URL fragment so they never reach a server log, and the response is identical whether or not the account exists.
* **CSRF.** Cookie endpoints need SameSite=Strict, a custom `X-Requested-With` header and a matching `Origin`.
* **Authorization.** Every query is scoped to the signed in lecturer. Another lecturer's course or project is reported as not found, so ids can not be probed.
* **Input.** Unknown fields are rejected. Strings are trimmed, length limited and free of control characters. Course defaults are fixed choices, never free text, so nothing there can carry instructions to the model. Request bodies are capped at 1 MB.
* **Rate limits** on log in, sign up and password reset.
* **Headers.** Strict CSP, nosniff, no framing, no referrer, HSTS over HTTPS, trusted hosts and a CORS allow list of one origin.
* **Errors** follow RFC 9457 problem details with a stable `code`. Server errors never leak internals. Validation errors never echo submitted values.
* **Secrets** come from the environment only. Production refuses to start with a weak JWT secret, a plain HTTP frontend origin or the console mailer.
* **Logs** are JSON with a request id on every line. They never contain passwords, tokens, query strings or slide content.

## Product rules enforced here

* A workspace is a course. A project belongs to one course and starts from its defaults.
* Opening a project only reads stored results. It never calls the model.
* Each lecturer has a monthly limit (20 dollars unless the admin sets another). At the limit AI actions stop, while viewing, editing by hand and downloading keep working (`UsageService.ensure_within_limit`).
* The model name is stored for admins only and never sent to lecturers.

## Next

The upload and new project wizard, the pipeline copied from `slideshift-lab`, the editors, the admin pages, and a real mailer for production.
