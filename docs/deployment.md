# SEQ-HELIX deployment guide (Phase 1)

Phase 1 ships in two supported shapes:

1. **Local workstation** — Python + Node + engines on the host, SQLite and local filesystem,
   in-process queue. This is what was verified during development.
2. **Container** — one multi-arch image (API + bundled UI + engines), a named data volume, one
   process. Compose file in `deploy/compose.yaml`.

> Research use only. Not for clinical diagnosis.

## 1. Prerequisites

| Component | Version | Notes |
|---|---|---|
| Python | ≥3.11 (3.13 tested) | `python3 -m venv` |
| Node | 20+ | only to build the web bundle |
| MAFFT | 7.526 tested | `brew install mafft` / distro package |
| MUSCLE | 5.3 | upstream release binary, placed at `tools/bin/muscle` |
| parasail | 1.3.4 | Python package; on Linux arm64 it compiles from source (needs build tools) |
| Docker | any recent | optional, only for the container profile |

Check everything at once:

```bash
bin/seqal doctor
```

Doctor prints resolved engine versions, licences, the data directory, the database URL and the
engine PATH. Exit code 1 means an engine is unavailable.

### Installing the engines

**macOS (arm64, verified)**

```bash
brew install mafft automake libtool pkg-config gcc@11
# MUSCLE v5.3 release binary:
mkdir -p tools/bin
curl -fsSL -o tools/bin/muscle \
  https://github.com/rcedgar/muscle/releases/download/v5.3/muscle-osx-arm64.v5.3
chmod +x tools/bin/muscle
# parasail Python bindings:
SSL_CERT_FILE=$(python3 -c 'import certifi;print(certifi.where())') \
PATH=$(brew --prefix m4)/bin:$PATH \
  .venv/bin/pip install parasail
```

MUSCLE's macOS binary needs `libstdc++` from `gcc@11`; if `muscle -version` fails, install it
(`brew install gcc@11`) or build MUSCLE from source.

**Linux (Debian/Ubuntu)**

```bash
apt-get install -y mafft build-essential automake libtool pkg-config libstdc++6
curl -fsSL -o /usr/local/bin/muscle \
  https://github.com/rcedgar/muscle/releases/download/v5.3/muscle-linux-x86.v5.3   # amd64
# arm64: muscle-aarch64.v5.3
chmod +x /usr/local/bin/muscle
```

MUSCLE is GPL-3.0 and runs as a separate process; redistribution of the binary carries GPL
source obligations (see `docs/engine-licences.md`).

## 2. Local install

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
(cd apps/web && npm install && npm run build)
bin/seqal up
```

`bin/seqal` exports the src layout on `PYTHONPATH` itself, so it also works when the editable
install's `.pth` file is ignored (a macOS hidden-file quirk).

### Developer workflow

```bash
bin/seqal dev           # API with autoreload on :8010
bin/seqal web-dev       # Vite dev server on :5173, proxies /api to :8010
bin/seqal test          # pytest (unit, parity, end-to-end)
bin/seqal build         # rebuild the production web bundle
```

## 3. Configuration

All settings use the `SEQAL_` prefix and can come from the environment or a `.env` file.

| Variable | Default | Meaning |
|---|---|---|
| `SEQAL_DATA_DIR` | `./data` | blobs, run outputs, SQLite DB, temp |
| `SEQAL_DATABASE_URL` | `sqlite:///<data>/seqal.db` | SQLAlchemy URL (Postgres is designed but untested in Phase 1) |
| `SEQAL_AUTH_MODE` | `dev` | `dev` (no auth) or `api_key` |
| `SEQAL_API_KEY` | empty | required when `auth_mode=api_key`; clients send `X-API-Key` or `Authorization: Bearer` |
| `SEQAL_MAX_UPLOAD_MB` | `2048` | per-file upload limit |
| `SEQAL_MAX_ALIGNMENT_CELLS` | `40000000` | rows × columns quota for MSA |
| `SEQAL_MAX_INLINE_SEQUENCES` | `5000` | reserved for paste quotas |
| `SEQAL_RUN_TIMEOUT_SECONDS` | `1800` | wall-clock limit per engine process |
| `SEQAL_RUN_WORKERS` | `2` | in-process worker threads |
| `SEQAL_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | comma-separated allowed origins |
| `SEQAL_ENGINE_PATH` | `tools/bin` | extra directory prepended to the engine PATH |
| `SEQAL_HOST` / `SEQAL_PORT` | `127.0.0.1` / `8010` | bind address used by `bin/seqal up` |

**Single process only.** The queue and executor are in-process. Do not run multiple uvicorn
workers or replicas against the same data directory; a shared queue (Redis/Celery) and object
store (MinIO/S3) are Phase 1.5 work described in the design docs.

## 4. Container

```bash
docker compose -f deploy/compose.yaml up --build
# UI + API: http://127.0.0.1:8010
```

The image:

* builds the web bundle in a Node stage;
* compiles parasail in a Python build stage (no aarch64 wheel exists, so a source build is
  required);
* installs MAFFT from Debian and pins MUSCLE v5.3 per architecture from upstream releases;
* runs as an unprivileged user (uid 10001) with a `/data` volume and a healthcheck.

Multi-arch build/publish:

```bash
docker buildx build --platform linux/amd64,linux/arm64 \
  -f deploy/Dockerfile -t registry.example.org/seqal:0.1.0 --push .
```

### Data and backup

Everything lives under `SEQAL_DATA_DIR` (container `/data`):

```
data/
  seqal.db            SQLite database (WAL)
  blobs/<xx>/<sha256> content-addressed inputs
  runs/<run-id>/      work dirs, artifacts, provenance.json
  tmp/                engine temp files
```

Back up the whole directory (or the named volume). Runs and provenance are self-contained; the
database indexes them.

## 5. Operations

* **Health** — `GET /api/v1/health` returns status, version, engine counts and executor.
* **API docs** — `/api/docs` (OpenAPI UI), `/api/openapi.json`.
* **Audit** — `GET /api/v1/audit` lists uploads, runs, downloads, exports and overrides.
* **Logs** — uvicorn logs to stdout; run each with `docker compose logs -f seqal`.
* **Upgrade** — replace the image/code, keep `/data`, restart. The schema is created on start;
  Phase 1 has no destructive migrations.
* **Reset the database** — `bin/seqal db-reset` (keeps blobs and run outputs).

## 6. Security notes

* No shell is used: engines receive argv arrays only, and all user-controlled paths are
  generated server-side.
* Uploads are streamed to a temp file with a hard size cap and parsed before storage.
* API keys are compared in constant time; audit records the actor. The bundled UI stores the
  key in browser local storage and sends it only in headers — including the progress stream,
  which uses a header-authenticated streamed fetch rather than `EventSource`, so keys never
  appear in URLs or access logs.
* The `/api/v1/health` and catalogue routes (`engines`, `presets`) stay public for probes; all
  data and action routes require the key when auth is enabled.
* The container runs unprivileged with `no-new-privileges`; only `/data` is writable.
* TLS and OIDC/Keycloak termination are expected at a reverse proxy in Phase 1; bundled
  Keycloak is planned as described in the design docs, not yet wired into the UI.
