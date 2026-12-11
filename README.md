# scrape_stack

Unified docker-compose stack that brings up the full web scraping service suite in one command.

## Services

| Service | Host Port | Description |
|---|---|---|
| webcache | 8000 | HTTP response cache |
| imgcache | 8010 | Image dedup cache |
| filecache | 8030 | Generic file cache |
| vidcache | 8020 | Video dedup cache |
| request-auth-server | 9000 (gRPC), 9003 (HTTP) | Rate-limit permit server |
| request-auth-api | 9001 | Management REST API |
| postgres | 5433 (host) | Shared Postgres 16 (mapped to 5433 to avoid host conflicts) |
| browserless | 4000 | Headless Chrome for webcache `/render` |

> **Note:** These ports match the canonical per-service ports. Stop any individually-running service stacks before starting scrape_stack.

## Setup

Copy the example env file and set a strong Postgres password:

```bash
cp .env.example .env
# edit .env and set POSTGRES_PASSWORD
```

## Commands

**Start**
```bash
docker compose up -d
```

**Stop**
```bash
docker compose down
```

**Restart a service**
```bash
docker compose restart <service>
```

**Rebuild and restart**
```bash
docker compose up -d --build
```

**Logs**
```bash
docker compose logs -f <service>
```

## Optional Monitoring Stack (OTEL + Prometheus + Grafana)

You can keep monitoring optional by using the side compose file at the repo root:

**Start app + monitoring**
```bash
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```

**Start monitoring only**
```bash
docker compose -f docker-compose.monitoring.yml up -d
```

**Stop monitoring**
```bash
docker compose -f docker-compose.monitoring.yml down
```

| Service | Host Port |
|---|---|
| OTEL Collector (gRPC) | 4317 |
| OTEL Collector (HTTP) | 4318 |
| Collector Prometheus endpoint | 8889 |
| Prometheus UI | 9090 |
| Grafana UI | 3000 |

Grafana is auto-provisioned with Prometheus and auto-loads dashboards from:
- `services/webcache/grafana-dashboard.json`
- `services/imgcache/grafana-dashboard.json`
- `services/filecache/grafana-dashboard.json`
- `services/vidcache/grafana-dashboard.json`
- `services/request_authorization/grafana-dashboard.json`
- `tools/http-test-service/grafana-dashboard.json`

## Helm Chart (separate from `k8s/`)

A standalone Helm chart is available under `helm/scrape-stack/`.  
The existing `k8s/` manifests are left as-is.

**Render templates**
```bash
helm template scrape-stack ./helm/scrape-stack -n scrape-stack
```

**Install**
```bash
helm upgrade --install scrape-stack ./helm/scrape-stack -n scrape-stack --create-namespace
```

**Customize**
```bash
helm upgrade --install scrape-stack ./helm/scrape-stack -n scrape-stack --create-namespace -f my-values.yaml
```

## Releases

Images are built only by CI. Each image and client library has its own workflow in
`.github/workflows/`, which runs when its folder (or the workflow itself) changes:

| Workflow | Builds |
|---|---|
| `request-auth-server`, `request-auth-api` | the request-auth images |
| `webcache`, `imgcache`, `filecache`, `vidcache` | the cache images |
| `cache-browser-api`, `cache-browser-ui` | the cache browser images |
| `http-test-service` | the load-test target image |
| `request-auth-client`, `cache-client` | nothing: tests and a package build (publishing to PyPI is by hand) |
| `helm-ci` | lints the chart and publishes it on `main` |

A pull request runs the tests and builds the image without pushing it. A push to `main` or `dev`
runs the tests, then pushes the image tagged `sha-<first 12 characters of the commit>` and
`<YYYYMMDD>.<run number>`, plus `latest` from `main`. The run's summary names the pushed sha tag.

To release a change:

1. Push it and wait for its workflow to pass.
2. **Dev first:** on the `dev` branch, pin the sha tag in `helm/scrape-stack/values-dev.yaml`
   under `images:`; Argo deploys it to `scrapestack-dev`.
3. **Then prod:** on `main`, pin the same tag in `helm/scrape-stack/values.yaml` and bump
   `version` in `Chart.yaml` (`helm-ci` fails on a chart version that is already published). Then
   remove the dev override, so dev follows `main` again.

Pod templates carry no chart-version label, so a release restarts only the pods whose image or
settings changed.

## Database schemas

Every service's tables are defined only by its Alembic migrations; no service creates or alters a
table when it starts. Each image carries its migrations and applies them with `python -m app.migrate`:

| Service | Migrations | Database |
|---|---|---|
| request-auth (server + API) | `services/request_authorization/api/migrations/` (API image) | `request_auth` |
| webcache | `services/webcache/migrations/` | `webcache` |
| imgcache | `services/imgcache/migrations/` | `imgcache` |
| filecache | `services/filecache/migrations/` | `filecache` |
| vidcache | `services/vidcache/migrations/` | `vidcache` |

- **Helm / Argo CD:** one `<service>-migrate` job per database, a pre-install/pre-upgrade hook. Argo CD
  runs them as PreSync hooks, before anything else syncs, and a failed migration stops the sync.
- **docker compose:** a `<service>-migrate` service per database, which the service waits for.
- **SQLite** (the caches' standalone default): run `python -m app.migrate` once before starting the
  cache; filecache and vidcache take `--config <file>` to find the same database the service uses.

`app.migrate` is safe to run any number of times. A database whose tables were made before the
migrations (by the old startup code) is stamped at the baseline revision, never altered.

To change a table, write a new revision in that service's `migrations/versions/` (`alembic revision
--autogenerate` drafts one; review it), update `app/models.py` to match, and run
`tests/test_migrations.py` against Postgres (`TEST_POSTGRES_URL`; CI starts one). The tests check
that a new database matches the models and prod's tables, and that existing tables keep their rows.

## Data

All persistent data is stored under `./data/` (created automatically on first start):

- `./data/postgres` — Postgres data directory
- `./data/webcache` — webcache local file storage
- `./data/imgcache` — imgcache local file storage
- `./data/filecache` — filecache local file storage
- `./data/vidcache` — vidcache local file storage
- `./data/request-auth` — request-auth SQLite database

> The request-auth server uses SQLite (shared between the Go server and Python API via a volume mount). The four cache services all connect to the shared Postgres instance.

## OTEL

Use `docker-compose.monitoring.yml` to run the bundled local OTEL monitoring stack when needed.
