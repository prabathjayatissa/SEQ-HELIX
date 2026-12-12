# Repository layout

One repository, two runtimes (TypeScript web, Python services), plus pipeline and deployment
assets. Workspaces are managed by `pnpm` (web) and `uv` (Python); no cross-runtime coupling
beyond the OpenAPI contract.

```
SEQ-HELIX/
├── bin/
│   └── seqal                     # single entrypoint: up|down|migrate|seed|test|cli
├── apps/
│   └── web/                      # React + TypeScript (Vite)
│       ├── src/
│       │   ├── app/              # routing, providers, error boundaries
│       │   ├── features/
│       │   │   ├── intake/       # paste, upload, import, detection wizard
│       │   │   ├── align/        # engine picker, preset advisor, expert panel
│       │   │   ├── runs/         # queue, progress, error catalogue, rerun
│       │   │   ├── viewers/      # msa, pairwise, chromatogram, dotplot, synteny, tree, structure
│       │   │   ├── genome/       # igv.js adapter (phase 2)
│       │   │   └── export/
│       │   ├── components/       # design system primitives (Radix + Tailwind)
│       │   ├── lib/              # api client (generated from openapi.yaml), hooks, formatters
│       │   └── a11y/             # focus management, live regions, test helpers
│       ├── e2e/                  # Playwright
│       └── public/
├── services/
│   ├── api/
│   │   ├── src/seqal/
│   │   │   ├── main.py
│   │   │   ├── api/              # routers per resource, problem+json handlers
│   │   │   ├── core/             # config, auth, rbac, rls session, limits, logging
│   │   │   ├── models/           # SQLAlchemy 2.0 models (mirror docs/data-model.md)
│   │   │   ├── schemas/          # Pydantic v2 request/response models
│   │   │   ├── storage/          # S3/MinIO client, content-addressed blobs, signed URLs
│   │   │   ├── intake/           # format probe, gzip/bgzf, AB1/PDB parsers, accession import
│   │   │   ├── detect/           # molecule/platform/assay inference + recommendation rules
│   │   │   ├── execution/        # executor protocol + local/nextflow/k8s/slurm
│   │   │   ├── engines/          # plugin directories (one per engine) + _schema/
│   │   │   ├── runs/             # state machine, admission control, progress bus
│   │   │   ├── provenance/       # record builder, hashing, RO-Crate writer
│   │   │   ├── exports/          # FASTA/Clustal/Stockholm/PHYLIP/PAF/MAF/SVG/PDF renderers
│   │   │   └── search/           # BLAST+/HMMER job wrappers, database registry
│   │   ├── alembic/
│   │   └── tests/
│   │       ├── unit/
│   │       ├── integration/      # real Postgres/MinIO via testcontainers
│   │       ├── golden/           # per-engine expected outputs
│   │       └── e2e/
│   ├── worker/
│   │   └── src/seqal_worker/     # Celery tasks; parse engine progress -> events
│   └── cli/
│       └── src/seqal_cli/        # Typer client generated from OpenAPI
├── pipelines/
│   ├── qc/                       # phase 2: fastqc, fastp, nanoplot, filtlong
│   ├── mapping/                  # phase 2: bwa-mem2, bowtie2, minimap2, star, hisat2
│   ├── variants/                 # phase 2: bcftools, deepvariant, sniffles2
│   ├── singlecell/               # phase 3: starsolo, salmon, kallisto
│   ├── methylation/              # phase 3: bismark, modkit
│   ├── epi3d/                    # phase 3: chip, atac, cut&run, hic
│   ├── assembly/                 # phase 4: spades, flye, hifiasm
│   └── modules/                  # shared nf modules + pinned container refs
├── deploy/
│   ├── compose/                  # workstation stack (docker-compose.yml, Caddyfile)
│   ├── helm/                     # Kubernetes chart
│   ├── slurm/                    # sbatch templates + site config example
│   └── images/                   # Dockerfiles per engine image, digest lockfile
├── data/
│   ├── examples/                 # tiny public datasets + LICENCE/NOTICE per dataset
│   └── refs/                     # dev-only reference/db manifests (not binaries)
├── docs/                         # this design set + user guide + API docs (generated)
├── tests/
│   └── equivalence/              # raw-CLI vs API comparison harness (all engines)
├── scripts/
│   ├── pin_engines.py            # resolve versions -> container digests -> lockfile
│   └── verify_licences.py        # re-check recorded licence hash + SPDX against source
├── .github/workflows/            # ci: lint, unit, integration, golden, a11y, image scan
├── docker-compose.yml            # dev convenience symlink to deploy/compose
├── pyproject.toml                # uv workspace root
├── pnpm-workspace.yaml
└── README.md
```

Phase 1 creates only what it needs from this tree: `apps/web` (intake, align, runs, viewers/msa,
viewers/pairwise, export), `services/api` (api, core, models, schemas, storage, intake, detect,
execution/local, engines/{parasail,mafft,muscle}, runs, provenance, exports), `services/worker`,
`services/cli`, `deploy/compose`, `deploy/images`, `data/examples` and `tests/equivalence`. The rest
is created by the phase that owns it — no empty scaffolding is committed ahead of need.

## Boundaries
| Boundary | Rule |
|---|---|
| Web ↔ API | Only `docs/openapi.yaml`; client is generated, no hand-written fetch shapes |
| API ↔ engines | Only `EngineAdapter` + `manifest.yaml`; no engine-specific code outside its directory |
| API ↔ storage | Only `seqal.storage`; routers never touch S3 directly |
| API ↔ DB | Only repositories; routers never write SQL |
| Pipelines ↔ API | Pipelines read a generated `params.json` + staged inputs, write `outputs.json`; the API never parses Nextflow logs for semantics |

## Testing pyramid

1. **Unit** (fast, no I/O): parameter validation and argv rendering, detection rules, provenance
   canonicalisation, export rendering, state machine.
2. **Golden/equivalence** (per engine, in CI with pinned images): run the engine directly with the
   argv the adapter produces, and through the full API path; compare outputs semantically
   (alignment identity/gaps/score, or normalized SAM records) rather than byte-for-byte where the
   engine is non-deterministic. Deterministic engines additionally compare bytes.
3. **Integration**: real Postgres + MinIO via testcontainers; upload → detect → run → artifact →
   export; RLS cross-project access tests; quota rejection tests; cancellation tests.
4. **E2E**: Playwright, keyboard-only paths for the full bench-scientist flow; axe-core on every
   page; visual regression on viewers.
5. **Security**: `pip-audit`, `npm audit`, container scanning (Trivy), secret scanning, and a
   negative test suite asserting no shell metacharacter in any parameter can reach a process.

## CI gates (must pass before merge)

lint + typecheck (mypy strict, tsc strict) · unit · integration · golden (changed engines only) ·
Playwright smoke · axe · OpenAPI breaking-change check · image scan · licence register unchanged
or explicitly updated with a new `verified_on` date.
