# Local Development

Two supported paths: Docker Compose (all services) and native processes (fastest on Windows).

## Option A — Docker Compose

Prerequisites: Docker Desktop/Engine with Compose v2, and Node/npm only for host-side web
commands. Compose uses its own PostgreSQL volume and does **not** touch the host database on
port 5432.

1. Create the Compose environment file (git-ignored):

   ```bash
   cp .env.compose.example .env.compose
   ```

2. Fill in `POSTGRES_PASSWORD` (URL-safe), `APP_SECRET_KEY` (for example
   `openssl rand -hex 32`) and `INTEGRATION_ENCRYPTION_KEY` (needed before configuring
   integrations). Never commit `.env.compose`.

3. Start everything:

   ```bash
   docker compose --env-file .env.compose up --build
   # or, with GNU Make:
   make dev
   ```

4. Open:

   | URL | Service |
   |---|---|
   | `http://localhost:3000` | Next.js web app |
   | `http://localhost:8000/api/v1/health` | API liveness |
   | `http://localhost:8000/api/v1/ready` | API readiness (database) |
   | `http://localhost:8000/api/docs` | OpenAPI UI |

The API container runs `alembic upgrade head` before starting. The database init script creates
`docuflow_dev` and `docuflow_test` on first initialization.

### Services

| Service | Image/build | Port | Notes |
|---|---|---|---|
| `db` | `postgres:18-alpine` | `5433` → 5432 | Volume `postgres_data`; test DB created by init script |
| `api` | `apps/api/Dockerfile.dev` | `8000` | Source bind-mounted; `--reload`; migrations on start |
| `worker` | same API image | — | Polls the durable jobs queue; no production handlers yet |
| `web` | `apps/web/Dockerfile.dev` | `3000` | Next dev server; source bind-mounted; proxies `/api` to `api:8000` |

Storage uses the `storage_data` volume at `/data/storage` (local filesystem adapter).

### Common commands

```bash
make compose-config          # validate resolved config
make dev                     # build + start
make logs                    # follow logs
make migrate-docker          # run migrations inside the API container
make down                    # stop containers, keep volumes
```

Without Make:

```bash
docker compose --env-file .env.compose up --build
docker compose --env-file .env.compose logs -f --tail=100
docker compose --env-file .env.compose down
```

### Resetting the Compose database

The init script only runs when the data volume is empty. Deleting the volume destroys all
Compose database data and requires explicit intent:

```bash
docker compose --env-file .env.compose down -v   # destructive: removes volumes
```

Do not run this against staged or production data.

### Windows notes

- Bind mounts work but can be slower; `WATCHPACK_POLLING=true` is set for the web container.
- Host port 5433 avoids the existing PostgreSQL 18 service on 5432.
- Docker Desktop must be running (WSL2 backend for Linux containers).

## Option B — Native processes

Useful when Docker is unavailable or restart speed matters. Requires Python 3.13 + `uv`,
Node 24 + npm, and the host PostgreSQL 18 setup described in `docs/architecture/DATABASE.md`.

```bash
# dependencies
npm ci
cd apps/api && uv sync --frozen && cd ../..

# API
cd apps/api
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000 --no-access-log

# web (second terminal, repository root)
npm run dev:web

# worker (third terminal)
cd apps/api && uv run python -m app.workers.runner
```

The web app proxies `/api/*` to `API_ORIGIN` (default `http://127.0.0.1:8000`).

## Verification

```bash
# API
curl http://127.0.0.1:8000/api/v1/health
curl http://127.0.0.1:8000/api/v1/ready

# Web
curl -I http://127.0.0.1:3000/login

# Proxy (browser-facing path)
curl http://127.0.0.1:3000/api/v1/health
```

Register at `http://localhost:3000/register`, create an organization, and confirm it appears in
the organization switcher.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `port is already allocated` | Host 5433/8000/3000 in use; stop the conflicting service or change the port mapping |
| API container exits on start | Check `make logs`; usually missing `.env.compose` values or a failed migration |
| Web shows 500 for `/api/*` | API not healthy yet; check `docker compose ps` and API logs |
| Login redirects back | Cookies require the same host; use `localhost`, not a mix of `127.0.0.1` and `localhost` |
| Test DB missing in Compose | Volume was created before the init script; recreate the volume only if data loss is acceptable |
| Slow file watching on Windows | Polling is enabled; for faster feedback use native processes |
