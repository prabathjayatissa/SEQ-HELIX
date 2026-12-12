# SEQ-HELIX — Sequence Alignment Platform

Web platform for sequence intake, format/molecule detection, pairwise alignment, multiple
sequence alignment, interactive viewers, export and reproducible provenance.

**Developed by Dr Prabath Jayathissa, University of Applied Sciences Technikum Wien.**

**Phase 1 is implemented and verified on macOS (arm64) in local mode.** Phase 1 is a vertical
slice: paste or upload → detect → pairwise (parasail) or MSA (MAFFT 7.526 / MUSCLE v5.3) →
view → export, with a provenance record and a one-command start.

> **Research use only (RUO).** Not for clinical diagnosis, treatment decisions or patient
> management. See [`docs/architecture.md`](docs/architecture.md) §10.

## Quick start (verified)

Prerequisites: Python 3.11+, Node 20+, and the engines (`mafft` on `PATH`, MUSCLE v5 in
`tools/bin/`, parasail via the Python package). Run `bin/seqal doctor` to see exactly what is
missing.

```bash
# one command: API + bundled web UI
bin/seqal up
# → http://127.0.0.1:8010        (UI)
# → http://127.0.0.1:8010/api/docs (OpenAPI UI)
```

First-time setup on another machine:

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
(cd apps/web && npm install && npm run build)
brew install mafft gcc@11                     # macOS; see docs/deployment.md for Linux
# MUSCLE v5.3 → tools/bin/muscle (upstream release binary)
bin/seqal doctor && bin/seqal up
```

Container (multi-arch image; Docker daemon required):

```bash
docker compose -f deploy/compose.yaml up --build
```

## What Phase 1 does

| Capability | Implementation |
|---|---|
| Intake | FASTA / FASTQ, plain or gzip; paste, drag-and-drop, upload; bundled real examples |
| Detection | format, compression, DNA/RNA/protein/mixed, IUPAC ambiguity, length stats, platform heuristics |
| Advice | recommended engine + preset with a written rationale, warnings and alternatives |
| Pairwise | parasail 1.3.4 in-process: global, local, semi-global, overlap; nucl. or protein matrices; affine gaps |
| MSA | MAFFT 7.526 (`auto`, L-INS-i/E-INS-i/G-INS-i, FFT-NS-1/2) and MUSCLE v5.3 |
| Viewer | canvas MSA viewer (virtualised, chunked windows, consensus + conservation, 3 schemes) and pairwise viewer with midline |
| Export | FASTA, Clustal, Stockholm, PHYLIP, CSV, SVG, PNG, PDF (from the stored result artifact) |
| Provenance | engine id/version, exact argv, executable SHA-256, parameters + hash, input/output SHA-256, timings, executor, recommendation and override reason |
| Operations | quotas, size/time limits, audit log, optional API-key auth (UI field + header-based API), one-command start, Docker/compose |

Deferred to Phase 1.5 and later: BLAST+/HMMER + database registry, Infernal/T-Coffee/Clustal
Omega, AB1 + chromatogram, dot plot/tree, extra sequence formats, tus resumable uploads,
accession import. See [`docs/phase-1-plan.md`](docs/phase-1-plan.md).

## How correctness is demonstrated

* **Engine parity** — the pairwise adapter's score is compared to a direct
  `parasail.nw_trace` call; the MAFFT adapter's output is compared line-for-line with a raw
  `mafft --auto` run on the same staged input.
* **End-to-end API tests** — detect → run → artifacts → window → all exports → provenance →
  re-run, using `TestClient` against a real engine.
* **Export tests** — every format, ragged/single-row rejection, SVG escaping, PHYLIP name
  deduplication, PDF/PNG pagination/limits.
* **Provenance tests** — schema, RUO flag, order-independent parameter hashing, document hash
  stability.

```bash
bin/seqal test        # 56 tests
bin/seqal doctor      # engine availability + pinned versions
```

## Repository layout

```
bin/seqal                     developer/operator entry point
services/api/src/seqal/       FastAPI app, engines, detection, runs, exports, provenance
apps/web/                     React + TypeScript + Vite single-page UI
deploy/                       Dockerfile (multi-arch) and compose stack
data/examples/                bundled real datasets (UniProt / NCBI RefSeq)
docs/                         design, API contract, licences, plan, user and deployment guides
tests/                        unit, parity and end-to-end tests
```

More detail: [`docs/repository-layout.md`](docs/repository-layout.md).

## Documentation

| Document | Contents |
|---|---|
| [`docs/user-guide.md`](docs/user-guide.md) | step-by-step use of the UI, exports, provenance, troubleshooting |
| [`docs/deployment.md`](docs/deployment.md) | local install, engines, environment variables, Docker/compose, operations |
| [`STATUS.md`](STATUS.md) | what is done, what is verified, known limitations, next steps |
| [`docs/architecture.md`](docs/architecture.md) | components, executor, plugin protocol, provenance, security, limits |
| [`docs/data-model.md`](docs/data-model.md) | PostgreSQL schema and object-storage layout (Phase 1 uses SQLite/local FS) |
| [`docs/api.md`](docs/api.md) + [`docs/openapi.yaml`](docs/openapi.yaml) | REST contract; Phase 1.5 routes marked `x-phase: "1.5"` |
| [`docs/engine-licences.md`](docs/engine-licences.md) | licence register for 45 engines and restricted-engine policy |
| [`docs/phase-1-plan.md`](docs/phase-1-plan.md) | scope, acceptance criteria, equivalence testing |
| [`docs/open-questions.md`](docs/open-questions.md) | answered decisions (licence, distribution, Keycloak, Kubernetes, GPU) |

## Guiding constraints

1. **No algorithm reimplementation.** Every alignment/scoring result comes from a pinned,
   unmodified upstream engine behind a common adapter.
2. **No mocked results.** A result either carries a real engine invocation or is labelled as a
   failure. Demo datasets are real public data with recorded provenance.
3. **Process boundary, not linkage.** Engines run as separate processes (or the official
   parasail bindings) in pinned images, so copyleft engines do not contaminate the
   application's own licence and are replaceable.
4. **Every result is reproducible** from stored inputs, checksums, versions, parameters and
   reference build — with one-click re-run.

## Licence

Application code: **Apache-2.0**. Copyright 2026 Dr Prabath Jayathissa, University of Applied
Sciences Technikum Wien (see [`NOTICE`](NOTICE)). Bundled engines keep their own licences;
[`docs/engine-licences.md`](docs/engine-licences.md) is the authoritative register and must be
updated whenever an engine or its version changes. The build is commercially distributable:
restricted engines (US-align, modkit, ViennaRNA) are absent entirely, not merely opt-in.
