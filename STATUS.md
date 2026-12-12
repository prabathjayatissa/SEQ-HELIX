# SEQ-HELIX status — Phase 1

**State: implemented, verified locally on macOS arm64. Container profile written but not built
on this machine (Docker daemon unavailable).**

Developed by Dr Prabath Jayathissa, University of Applied Sciences Technikum Wien.

Research use only — not for clinical diagnosis.

## What exists

### Backend (`services/api/src/seqal/`)

| Module | Responsibility |
|---|---|
| `main.py` | FastAPI app, lifespan DB init, RFC 9457 problem handlers, static web serving |
| `api/routes.py` | 26 REST routes: health, engines, presets, examples, detection, files, runs, events (SSE), provenance, rerun, artifacts, windows, exports, audit |
| `bio/formats.py` | FASTA/FASTQ/gzip parsing, validation, molecule classification, length stats, platform heuristics |
| `bio/detect.py`, `bio/advisor.py` | detection payload and evidence-based engine recommendation |
| `engines/base.py` | `EngineSpec`, `RunContext` (incl. execution metadata), `ArtifactDraft` |
| `engines/parasail_engine.py` | pairwise global/local/semi-global/overlap, IUPAC-aware custom matrices, metrics, CIGAR, artifacts |
| `engines/cli_msa.py` | shared CLI-engine runner: staging, argv-only subprocess, validation, consensus/conservation summary |
| `engines/mafft.py`, `engines/muscle.py` | MAFFT 7.526 and MUSCLE v5.3 adapters, presets, parameter schemas |
| `engines/registry.py` | catalog with availability, resolved versions, licences, citations |
| `execution/local.py` | argv-only runner, timeouts, process-group kill, version probe, executable SHA-256 |
| `runs/service.py`, `runs/events.py` | quotas, persistent runs, thread-pool executor, SSE events, failure taxonomy, rerun |
| `provenance.py` | canonical parameter hashing, provenance document, document hash |
| `exports/render.py`, `exports/service.py` | FASTA, Clustal, Stockholm, PHYLIP, CSV, SVG, PNG, paginated PDF |
| `alignment.py` | cached alignment load + windowed viewer payloads |
| `storage.py` | content-addressed blob store (S3-compatible interface) |
| `seed.py` | default project and bundled example datasets |
| `cli.py` | `doctor`, `catalog`, `serve`, `version` |

### Frontend (`apps/web/`)

React 18 + TypeScript + Vite single-page app: input (paste/drop/upload/examples), detection
report with evidence, engine/preset/parameter selection, required override reason, streamed
progress, pairwise viewer with metrics and midline, virtualised canvas MSA viewer (consensus,
conservation, three colour schemes), summary with per-sequence identity, eight export formats,
provenance panel with JSON download, recent-run history, in-header API key control (for
auth-enabled deployments).

### Operations

* `bin/seqal` — `up`, `dev`, `web-dev`, `build`, `test`, `doctor`, `catalog`, `compose-up`,
  `compose-down`, `db-reset`.
* `deploy/Dockerfile` — multi-stage, multi-arch (compiles parasail on arm64, pins MUSCLE v5.3
  per architecture), unprivileged runtime, healthcheck.
* `deploy/compose.yaml` — single-process service with persistent volume.
* Docs: README, user guide, deployment guide, API/OpenAPI, data model, architecture, licences,
  Phase 1 plan.

## Verification performed

Environment: macOS 26 (Darwin, arm64), Python 3.13.7, Node 20, parasail 1.3.4, MAFFT 7.526,
MUSCLE 5.3 (`6d49a2f`), Chromium (in-app browser).

| Check | Result |
|---|---|
| `pytest` suite | **56 passed** in 2.2 s (formats, detection, engines, exports, provenance, API) |
| Pairwise parity | adapter score == direct `parasail.nw_trace(...).score`; kernel names recorded |
| MSA parity | MAFFT adapter output sequences == raw `mafft --auto` on the same staged input |
| API end-to-end | detect → run → artifacts → window → 8 exports → provenance → rerun, all 200/202 |
| Export contents | PNG signature, PDF header, Clustal/Stockholm/PHYLIP/CSV structure, SVG escaping |
| Provenance | schema, RUO flag, canonical parameter hash (order-independent), argv/executable hash, doc hash |
| API-key mode | UI key dialog, 401 before the key, all reads/writes and the progress stream after it, zero console errors |
| UI pairwise | paste 2 proteins → detect → run parasail → alignment + metrics + provenance rendered, 0 console errors |
| UI MSA | example 4 proteins → detect → run MAFFT → canvas viewer, 4×149, consensus/conservation, horizontal scrolling verified |
| Fresh-run provenance | includes `engine.execution.argv` (resolved executable), exit code, duration, executable SHA-256 |

Run IDs from the verification session are visible in the app's Recent runs list; every one has
a provenance document under `data/runs/<id>/provenance.json`.

## Known limitations and deliberate deviations

1. **Local profile uses SQLite + local filesystem + in-process thread queue.** The design docs
   describe PostgreSQL + MinIO + Redis/Celery; those are Phase 1.5. SQLAlchemy models mirror the
   documented schema, and storage is behind an S3-shaped interface, so the swap is contained.
2. **Single process.** The queue lives in the process; do not run multiple workers/replicas.
3. **Cancellation** is supported for queued runs only; cancelling a running engine is a Phase
   1.5 item (process-group kill exists in the runner but is not exposed mid-run).
4. **parasail does not compute E-values.** They are returned as `null` with an explicit note;
   no estimate is fabricated.
5. **Overlap mode** uses parasail's semi-global kernel because 1.3.4 exposes no dedicated
   overlap kernel; the effective function is recorded in metrics and provenance.
6. **Authentication** supports an API key at the API layer and in the UI (`API key` button);
   Keycloak/OIDC sign-in is not wired into the UI yet. The progress stream is authenticated by
   header via streamed fetch, so keys do not appear in URLs.
7. **No GPU path** (matches the development decision); all engines are CPU.
8. **Restricted engines absent**: US-align, modkit and ViennaRNA are not present at all, per the
   commercially-distributable build decision.
9. **Docker image not built here** — the Docker daemon was unavailable. The Dockerfile and
   compose file follow the verified local install, but container build/run remains to be
   exercised on a Docker host (including arm64 parasail compilation).
10. **Linux runtime not exercised** — commands are documented, but only macOS was run.

## Next steps

1. Build and run `deploy/compose.yaml` on amd64 and arm64; fix any container-only issues.
2. Phase 1.5: BLAST+/HMMER + database registry, Infernal/T-Coffee/Clustal Omega, AB1 +
   chromatogram, dot plot/tree, GenBank/EMBL/PDB/mmCIF/SAM/BAM/CRAM/VCF/BED/GFF intake, tus
   resumable uploads, accession import.
3. Shared infrastructure: Postgres, MinIO/S3, Redis/Celery workers, Keycloak UI flow.
4. Running-run cancellation, live queue introspection, per-user quotas.
5. CI: lint, pytest, web typecheck/build, multi-arch image build, Playwright UI smoke test.

## How to reproduce the verification

```bash
bin/seqal doctor
bin/seqal test
bin/seqal build
bin/seqal up      # http://127.0.0.1:8010
```

Use the bundled examples: `hemoglobin_beta_pair.faa` (pairwise, protein) and
`hemoglobin_proteins.faa` (MSA, protein), or `hbb_mrna_pair.fna` / `hemoglobin_mrna.fna` for
nucleotides.
