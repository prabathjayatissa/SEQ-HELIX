# API specification (v1)

Base path: `/api/v1`. Machine-readable contract: [`openapi.yaml`](openapi.yaml) (OpenAPI 3.1).
The CLI is generated against this contract; the web app consumes only these endpoints.

> **Implementation note (Phase 1).** The running service publishes the authoritative,
> generated contract at **`/api/openapi.json`** (browsable at `/api/docs`). `openapi.yaml` in
> this directory is the Phase 0 design contract; it also reserves Phase 1.5 routes. The Phase 1
> implementation additionally exposes convenience endpoints used by the bundled UI
> (`GET /presets`, `GET /examples`, `GET /files`, `GET /files/{id}`, `GET /files/{id}/content`,
> `GET /runs`, `GET /artifacts/{id}`, `GET /artifacts/{id}/content`, `GET /audit`,
> `GET/POST /projects`). Where the design and the generated contract differ, the generated
> contract describes what this build actually does.

`openapi.yaml` specifies the short Phase 1 core (engines, intake, detection, runs, SSE,
provenance, artifacts, windowing, exports) plus the tus and accession-import routes that are
specified now and implemented in Phase 1.5 — those carry `x-phase: "1.5"` so generated clients
can hide them. The remaining rows in §2 are agreed interface names reserved for later phases and
will be added to the spec with their phase, so the contract never advertises an endpoint that does
not exist.

## 1. Conventions

- **Auth**: `Authorization: Bearer <OIDC access token>` or `X-API-Key: seqal_<id>_<secret>`
  (scoped, hashed at rest). Anonymous access is disabled by default.
- **Tenancy**: every user-data resource is reached through `/projects/{project_id}/…` or carries
  an implicit project (the server derives it from the run/file). A resource in another project
  returns `404`, not `403`, to avoid existence leaks.
- **Errors**: RFC 9457 `application/problem+json`:
  ```json
  { "type": "https://seqal.dev/errors/quota-exceeded",
    "title": "Resource request exceeds project quota",
    "status": 422,
    "detail": "Run needs 48 GB RAM; project limit is 16 GB.",
    "instance": "/api/v1/runs",
    "hint": "Reduce --max-memory or request a quota increase.",
    "code": "quota.exceeded" }
  ```
- **Pagination**: cursor-based, `?limit=50&cursor=…` → `{items, next_cursor}`.
- **Idempotency**: `Idempotency-Key` honoured on all `POST` that create runs/uploads/exports
  (24h replay window).
- **Concurrency**: `If-Match: <etag>` on mutable resources (`PATCH`, `DELETE`).
- **RUO**: all result-bearing responses include `"ruo": true`; exports embed the RUO footer.
- **Versioning**: additive changes only within `v1`; breaking changes go to `v2` with a
  deprecation window and `Sunset` header.

## 2. Endpoints (Phase 1 subset marked ✔)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health`, `/version` | liveness/readiness; build + engine inventory hash |
| ✔ GET | `/engines` | capability catalogue (drives UI, recommendation, expert panel) |
| ✔ GET | `/engines/{id}` | manifest: params JSON Schema, presets, licences, citations |
| ✔ GET/POST | `/projects` | list/create projects |
| ✔ GET/PATCH/DELETE | `/projects/{id}` | project settings, retention, legal hold |
| GET | `/projects/{id}/quota` · PATCH | quota read/update (admin) |
| ✔ POST | `/files` | small-file upload (multipart, ≤ 100 MB) |
| POST | `/files/uploads` | create resumable upload (tus 1.0) → `Location` — **Phase 1.5** |
| PATCH/HEAD | `/files/uploads/{id}` | append chunk / query offset — **Phase 1.5** |
| POST | `/files/uploads/{id}/complete` | finalise, checksum verify, create `FileObject` — **Phase 1.5** |
| ✔ GET/DELETE | `/files/{id}` | metadata / soft delete |
| ✔ GET | `/files/{id}/content` | streamed download (Range supported) |
| ✔ POST | `/files/{id}/detect` | format/molecule/platform/read-length detection (+evidence) |
| ✔ POST | `/detect` | detect on pasted sequence text (no file) |
| POST | `/imports/accessions` | NCBI/ENA/UniProt/PDB import → file + provenance — **Phase 1.5** |
| GET | `/references` · `/databases` | available builds / search DBs — **Phase 1.5** |
| ✔ GET | `/presets` | built-in + project presets |
| ✔ POST | `/runs` | validate, admit, create run (202) |
| ✔ GET | `/runs` | filter by project/status/engine/date |
| ✔ GET/DELETE | `/runs/{id}` | detail / cancel (DELETE = cancel while running) |
| ✔ GET | `/runs/{id}/events` | SSE progress stream (`stage`, `pct`, `message`, `log_tail`) |
| ✔ GET | `/runs/{id}/provenance` | provenance JSON (+ `?format=ro-crate`) |
| ✔ POST | `/runs/{id}/rerun` | replay stored spec → new run |
| ✔ GET | `/runs/{id}/artifacts` | result artifacts + summary metrics |
| ✔ GET | `/artifacts/{id}` | metadata |
| ✔ GET | `/artifacts/{id}/content?download=` | raw artifact (signed/proxied) |
| ✔ GET | `/artifacts/{id}/window` | windowed rows for virtualised MSA/pairwise viewer |
| ✔ POST | `/artifacts/{id}/exports` | render export: `fasta,clustal,stockholm,phylip,sam,bam,cram,paf,maf,vcf,csv,svg,png,pdf` |
| GET | `/exports/{id}` · `/exports/{id}/content` | export status / download |
| GET | `/search/blast` | submit BLAST/HMMER job against a database (async run) — **Phase 1.5** |
| GET | `/audit` | audit log (filter, admin) |
| GET | `/projects/{id}/export` | full project bundle (files + provenance) |

## 3. Core flows

### 3.1 Paste → align → export (bench-scientist path)

```http
POST /api/v1/detect
{ "text": ">a\nACGT…\n>b\nACGT…", "hint": null }
→ 200 { "format": "fasta", "molecule": "dna", "n_records": 2,
        "lengths": {"min": 812, "max": 812},
        "recommendation": { "engine": "parasail", "preset": "global-nt-default",
                            "why": "Two short nucleotide sequences of equal length; global
                                     Needleman–Wunsch with BLOSUM62-equivalent nucleotide
                                     matrix and affine gaps.", "alternatives": [...] } }

POST /api/v1/runs
{ "project_id": "…", "engine": "parasail",
  "params": { "mode": "global", "matrix": "nuc-ident", "gap_open": 5, "gap_extend": 2 },
  "inputs": [ { "role": "query", "text": ">a\nACGT…" },
              { "role": "target", "text": ">b\nACGT…" } ],
  "recommendation_override": false }
→ 202 { "id": "run_…", "status": "running", "events_url": "/api/v1/runs/run_…/events" }

GET /api/v1/runs/run_…/events        (SSE)
event: progress
data: {"stage":"align","pct":100,"message":"parasail 2.6.2 finished"}

GET /api/v1/runs/run_…/artifacts
→ 200 { "items": [ { "id":"art_…", "role":"alignment", "format":"sam",
                     "metadata": { "identity": 0.94, "similarity": 0.97, "gaps": 12,
                                   "score": 1842, "evalue": null } } ] }

POST /api/v1/artifacts/art_…/exports { "format": "clustal" }
→ 202 { "id": "exp_…", "status": "running" }
```

### 3.2 Large-file path (Phase 1.5)

`POST /files/uploads` → tus `PATCH` chunks (resumable, offsets validated) → `complete` with
client-side SHA-256; mismatch ⇒ `409 checksum.mismatch` and the upload is retained for retry.
Only after the blob exists can a run reference it, so a run can never point at a partial file.

### 3.3 Async run protocol

`queued → admitted → running → succeeded | failed | cancelled`. Terminal states are final.
Progress is emitted at least every 5 s and on every stage transition. SSE reconnects with
`Last-Event-ID` and replays from an in-Redis ring buffer; a client that misses events can poll
`GET /runs/{id}`. Cancellation is cooperative then forceful (SIGTERM, grace 30 s, SIGKILL on
the process group).

## 4. CLI mapping

```
seqal login                                  # device/OIDC flow, stores token in keychain
seqal upload ./reads.fastq.gz --project P     # tus, resumable, progress bar
seqal detect ./reads.fastq.gz                 # prints detection + recommendation + why
seqal align q.fa t.fa --engine parasail --preset global-nt-default -o out/
seqal run --engine mafft --input aln.fa --params '{"auto":true}' --watch
seqal runs list --project P --status failed
seqal artifacts get art_… --download
seqal export art_… --format phylip -o aln.phy
seqal provenance run_… -o prov.json
seqal rerun run_… --watch
```

Exit codes: `0` success, `2` invalid input/params, `3` quota/auth, `4` run failed,
`5` network. `--json` on every command emits the raw API payload.

## 5. Windowed viewer endpoint

Large alignments are never sent whole.

```http
GET /artifacts/{id}/window?row_start=0&row_count=200&col_start=0&col_count=5000
→ { "n_rows": 10000, "n_cols": 120000,
    "rows": [ { "id": "seq_0001", "start": 0, "seq": "ACGT--ACGT…" } ],
    "consensus": "ACGT…", "conservation": [0.99, 0.87, …],
    "gaps": [ { "col": 4123, "fraction": 0.42 } ] }
```

Server implementations may back this with a precomputed columnar cache (`.sx` sidecar) generated
once per artifact. Conservation/logo data are computed once, cached, and stored with the artifact
so viewers agree with exports.

## 6. Webhooks (optional, off by default)

`POST /projects/{id}/webhooks` registers an HTTPS endpoint; events `run.succeeded`,
`run.failed`, `export.ready` are delivered with HMAC-SHA256 signature, exponential retry for
24 h, and replay protection. Disabled in restricted projects unless explicitly allowed.
