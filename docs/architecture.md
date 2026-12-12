# Architecture

SEQ-HELIX is a self-hostable platform that turns "here is my sequencing data" into reproducible,
inspectable alignments. It exposes a guided UI for bench scientists, full parameter control for
bioinformaticians, and the same operations over a documented REST API and CLI.

---

## 1. System context

```
                      ┌──────────────────────────────────────────────┐
  bench scientist ───►│  Web app (React/TS)                          │
  bioinformatician ──►│  guided wizard ⇄ expert panel ⇄ viewers      │
  automation ────────►│  REST/OpenAPI  +  `seqal` CLI                │
                      └───────────────┬──────────────────────────────┘
                                      │ HTTPS, OIDC bearer/JWT
                      ┌───────────────▼──────────────────────────────┐
                      │  API service (FastAPI)                       │
                      │  authn/z · projects · validation · quotas    │
                      │  run orchestration · provenance · exports    │
                      └───┬───────────────┬───────────────┬──────────┘
                          │               │               │
              ┌───────────▼──┐   ┌────────▼───────┐  ┌────▼─────────────┐
              │ PostgreSQL   │   │ Redis          │  │ S3 / MinIO       │
              │ metadata,    │   │ queue, progress│  │ blobs, indexes,  │
              │ audit, RLS   │   │ pub/sub, cache │  │ results, exports │
              └──────────────┘   └────────┬───────┘  └──────────────────┘
                                          │
                      ┌───────────────────▼──────────────────────────┐
                      │  Executors (pluggable)                       │
                      │  local-subprocess │ Nextflow+nf modules │     │
                      │  Kubernetes jobs  │ Slurm sbatch         │     │
                      └───────────────────┬──────────────────────────┘
                                          │ argv only, no shell
                      ┌───────────────────▼──────────────────────────┐
                      │  Pinned engine containers                    │
                      │  parasail, MAFFT, BLAST+, minimap2, STAR,    │
                      │  Bismark, vg, Foldseek, IQ-TREE, SPAdes, …   │
                      └──────────────────────────────────────────────┘
```

## 2. Components

### 2.1 Web app (`apps/web`)
- React 18 + TypeScript, Vite, TanStack Query (server state), Zustand (UI state), Radix
  primitives + Tailwind, custom design tokens.
- **Virtualised viewers**: MSA canvas/WebGL renderer (target: 10k sequences × 100kb alignment
  scrolling at 60fps; server-side windowing via `/artifacts/{id}/window`), pairwise view,
  Sanger chromatogram, dot plot, synteny, tree, 3D superposition.
- Embedded third-party viewers kept behind adapters: **igv.js** (genome browser) and **Mol***
  (structures) so they can be replaced without touching feature code.
- Accessibility: WCAG 2.1 AA baseline — keyboard-complete workflows, focus management, ARIA
  live regions for progress, colour-blind-safe palettes, 4.5:1 contrast, no colour-only encoding.
- Wizard = "recommend → explain → override": every auto-detected choice shows the evidence
  (detected format, platform, read length distribution) and the reason for the preset.

### 2.2 API service (`services/api`)
- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0 + Alembic, `pysam`/`gemmi`/`pyfaidx`
  for file handling, `httpx` for reference/accession import.
- Responsibilities: identity/RBAC, project isolation, upload handling (resumable), format
  detection, parameter validation, quota admission, run creation and state machine, progress
  fan-out (SSE + WebSocket), provenance assembly, export rendering, audit logging.
- **Never** builds shell strings. Engines receive `argv: list[str]` plus a controlled
  environment; parameters come from typed manifests (JSON Schema), not free text.

### 2.3 Worker (`services/worker`)
- Celery (Redis broker) for phase 1; the task body only calls the executor abstraction, so the
  queue can be swapped for Kafka/Argo later.
- Two lanes: `interactive` (small inputs, sub-minute, immediate execution, higher priority)
  and `batch` (Nextflow pipelines, GPU, long-running).
- Admission control rejects over-quota work before it reaches an executor, with a structured
  reason ("needs 48 GB; project limit is 16 GB — request an increase").
- Heartbeats + lease expiry: a killed worker's job is rescheduled, never silently orphaned.

### 2.4 Executors (`services/api/src/seqal/execution`)
| Executor | Use | Notes |
|---|---|---|
| `LocalSubprocess` | Phase 1, workstation, small/medium jobs | rlimits + cgroup v2 caps (CPU, RSS, wallclock, no fork bombs), tool runs in its pinned image or a pinned virtualenv+binaries |
| `Nextflow` | multi-step pipelines (phases 2–4) | one Nextflow DSL2 module per step, pinned container digests, `-with-trace`/`-with-report` captured into provenance |
| `Kubernetes` | scale-out | one Job per engine invocation, resource requests from manifest, PVC/object-store staging |
| `Slurm` | HPC on-prem | `sbatch` with generated script from a template, never from user strings |

All executors implement the same contract: `submit(spec) -> handle`, `status(handle)`,
`cancel(handle)`, `logs(handle)`, `collect(handle) -> ArtifactRefs`.

### 2.5 Engine plugins (`services/api/src/seqal/engines/<engine>/`)
Every engine is a directory with a manifest and an adapter. The UI, API and recommendation
engine are all driven by the manifest; adding an engine requires no changes elsewhere.

```
engines/minimap2/
  manifest.yaml        # identity, licence, container digest, capabilities, params, resources
  adapter.py           # build_argv / validate / parse_outputs / estimate_resources
  tests/               # golden outputs vs raw CLI
```

**Adapter protocol (stable, versioned):**

```python
class EngineAdapter(Protocol):
    manifest: EngineManifest
    def validate(self, params: dict, inputs: list[InputRef]) -> dict: ...   # -> normalised params
    def build_argv(self, params: dict, inputs: list[InputRef], outdir: Path) -> list[str]: ...
    def estimate_resources(self, inputs: list[InputRef], params: dict) -> ResourceRequest: ...
    def parse_outputs(self, outdir: Path) -> list[ArtifactRef]: ...
    def parse_log(self, outdir: Path) -> RunMetrics: ...                    # versions, timings, warnings
```

Manifest essentials (schema in `engines/_schema/manifest.schema.json`):

```yaml
id: minimap2
version: "2.28"                      # pinned; adapter rejects other majors
container: ghcr.io/seqal/minimap2@sha256:<digest>
licence: { spdx: MIT, commercial_ok: true, verified_on: "2026-12-12" }
molecule: [dna, rna, cdna]
platforms: [ont, pacbio, illumina]    # what it is *good* at, drives recommendations
capabilities: [long_read_map, spliced_map, asm_map]
inputs: { query: [fastq, fasta], target: [fasta] }
params:                               # JSON Schema, rendered to argv by declarative slots
  - { name: preset, type: enum, values: [map-ont, map-hifi, sr, splice], default: map-ont }
  - { name: secondary, type: bool, flag: "--secondary", default: "no" }
argv: ["{exe}", "{preset.flag}", "-t", "{resources.threads}", "-a", "{query}", "{target}"]
outputs:
  - { role: alignment, format: sam, parser: pysam }
resources: { cpu_per_gb_input: 0.5, mem_gb_min: 4, wallclock_per_gb_min: 6 }
citations: ["Li 2018 Bioinformatics 34:3094"]
```

Parameter rendering rules: values are validated against the schema, enums are mapped to fixed
flag strings, ranges are clamped to manifested bounds, and unknown keys are rejected. Free-text
parameters exist only where the engine truly needs them (e.g. adapter sequences) and are passed
as a single argv element after charset validation — never through a shell.

## 3. Request/analysis lifecycle

1. **Intake** — `POST /files/uploads` (tus resumable) or `/files` (small), or
   `POST /imports/accessions` (NCBI/ENA/UniProt/PDB). Streaming checksum (SHA-256) computed on
   write; magic-byte + format probe; gzip/bgzip detected and indexed lazily.
2. **Detect** — `POST /files/{id}/detect`: format, molecule, alphabet (incl. IUPAC), read
   length stats, platform fingerprint (e.g. ONT read-length profile, AB1 trace presence),
   assay hints (bisulfite conversion rate, strand bias for RNA).
3. **Recommend** — deterministic rule set over (molecule, platform, read length, assay,
   reference availability) returns 1 primary + up to 2 alternatives with a human-readable
   `why` and the conflicting-evidence warnings. User override is recorded as
   `override_reason` in provenance.
4. **Plan** — run spec = engine + normalised params + inputs + reference/db + resource class.
   Validated and admitted against quotas.
5. **Execute** — small inputs inline; otherwise queued. Progress streamed as structured events
   (`stage`, `pct`, `message`, `engine_log_tail`).
6. **Collect** — parse outputs, index them, register artifacts, compute summary metrics.
7. **Provenance** — assemble the immutable record (§5) and write `provenance.json` + RO-Crate.
8. **View/Export** — viewers read windowed data from the API; exports are rendered server-side
   into the object store and served by signed URL.

## 4. Failure semantics

- A run has one terminal state: `succeeded`, `failed`, or `cancelled`. There is no "partial
  success" without an explicit artifact-level `degraded` flag and a visible warning.
- Engine stderr is preserved (last 200 KB) and mapped to a curated error catalogue:
  e.g. "BWA-MEM2 exited 1: reference index missing — rebuild indexes for build GRCh38.p14"
  with a one-click fix action.
- If an engine produces no output, the UI shows "no result produced", never an empty viewer that
  looks like a valid zero-length alignment.
- Timeouts kill the process group, not just the parent.

## 5. Provenance and reproducibility

Every run stores:

- input artifact IDs + SHA-256 + size + format
- engine id, exact version string (captured from the tool, not from config), container digest
- canonical JSON of normalised parameters + its SHA-256
- reference build id, source URL, checksums, index set version; database release identifier
- executor, resource request/usage, host or node, start/end timestamps, exit code
- recommendation that was shown, whether it was overridden and why
- outputs with checksums and their parsers' versions
- application version + git commit

Re-run semantics: `POST /runs/{id}/rerun` replays the stored spec. If the pinned engine,
reference or database version has changed since, the new run is created with
`reproduction_drift: true` and a field-level diff; the old run is never mutated. Provenance is
exportable as JSON and as an RO-Crate for archival.

## 6. Security and privacy

- **AuthN**: OIDC (Keycloak bundled; any compliant IdP works). Short-lived access tokens,
  refresh rotation, service accounts via scoped API keys (prefix + hash at rest).
- **AuthZ**: roles `viewer < analyst < project_admin < instance_admin`; permissions are checked
  in the service layer *and* enforced by PostgreSQL row-level security on `project_id`.
- **Isolation**: every object key, row and cache entry is project-scoped; cross-project reads
  are impossible even with a forged ID (RLS returns zero rows).
- **Transport/at rest**: TLS everywhere; S3 SSE (SSE-S3 or SSE-KMS), encrypted Postgres volume,
  optional client-side envelope encryption for `restricted` projects (key in KMS/Vault).
- **Audit**: append-only hash-chained `audit_event` table (actor, action, object, IP, UA,
  before/after hashes); exports of the audit log are signed.
- **GDPR posture**: human sequence = personal/sensitive data. Data minimisation (no sequence
  content in logs), retention rules per project, right-to-erasure (delete blobs + rows + caches,
  keep a tombstone hash for audit), data export, DPA-ready deployment docs, EU-region default,
  no third-party analytics or telemetry, no outbound calls except explicitly requested
  accession imports (logged, with host allowlist).
- **RUO**: persistent banner, first-run modal acknowledgement, `X-RUO` header and `ruo: true` in
  every result payload and export footer; no clinical reporting templates.

## 7. Quotas, validation and limits (defaults, all configurable)

| Limit | Default |
|---|---|
| Upload size | 20 GB/file (resumable), 200 GB/project |
| Inline (immediate) execution | ≤ 50 MB input, ≤ 2 CPU, ≤ 4 GB RAM, ≤ 120 s |
| Batch run | ≤ 64 CPU, ≤ 256 GB RAM, ≤ 7 days |
| Concurrent runs | 8/project (2 heavy) |
| Reference genomes | 8 active builds/instance (admin-managed) |
| API rate | 600 req/min/user, 20 run submissions/min |

Validation: size pre-check from `Content-Length` + streaming counter, magic bytes, parser dry-run
on first N records, alphabet sanity (nucleotide vs protein conflict), paired-end naming/consistency,
BAM/CRAM header/`@SQ` vs reference build compatibility, FASTA duplicate IDs, empty-record
rejection. Every rejection returns an actionable RFC 9457 problem document.

## 8. Deployment topologies

| Topology | Components | Notes |
|---|---|---|
| Workstation (dev + single-user prod) | docker compose: web, api, worker, postgres, redis, minio, keycloak(optional) | `./bin/seqal up`; data under `./data`; TLS via Caddy for LAN use |
| Kubernetes | same services + KEDA/HPA, one Job per engine invocation, S3 gateway | Helm chart; GPU node pool optional; per-namespace project isolation optional |
| Slurm/HPC | api+web on login node, worker submits `sbatch`, Postgres/S3 shared | no containers required if site modules are pinned by version; provenance records module hashes |

Sequencing for scale: **local → Kubernetes**, then Slurm only if a site requires it.

Development target is an **Apple-silicon (arm64) MacBook with no NVIDIA GPU**. Every Phase 1 image
is multi-arch (arm64 + amd64) and CPU-only, so development runs natively with no emulation.
GPU acceleration (DeepVariant and similar, Phase 2) is an optional production profile, never a
development dependency; results are identical, only slower.

Fully air-gapped operation is supported: no runtime network dependency, reference/database packs
installed from signed offline bundles.

## 9. Technology choices and rejected alternatives

| Concern | Choice | Why not the alternative |
|---|---|---|
| API | FastAPI | Django: heavier, async story weaker for streaming; Flask: no typed contract |
| Queue | Celery + Redis | arq simpler but weaker retries/visibility; Kafka overkill on-prem |
| Metadata | PostgreSQL + RLS | SQLite: no RLS/concurrency; document store: weak relational integrity for provenance |
| Blobs | S3/MinIO | NFS: no checksum/versioning/scale; DB blobs: bloat |
| Pipelines | Nextflow | Snakemake viable; Nextflow has stronger container+cloud+HPC portability and is the nf-core norm |
| MSA rendering | custom canvas + colocated worker | DOM tables fail past ~1k rows; MSAViewer not virtualised enough at target scale |
| Genome browser | igv.js (adapter) | embed IGV desktop: no browser story |
| Structures | Mol* (adapter) | NGL: less active, weaker selection model |

## 10. Intended use statement

SEQ-HELIX is research software. It is **not** a medical device, is **not** validated for clinical
use, and must not be used for diagnosis, screening, treatment selection or reproductive
decisions. Outputs can be wrong: parameters, references and databases are user-controlled.
Reports must not be filed in patient records without independent clinical-grade validation.

## 11. Phase mapping

- **Phase 1** (`docs/phase-1-plan.md`, ~37 d): paste/upload → detection → pairwise (parasail)
  and MSA (MAFFT, MUSCLE v5) → MSA + pairwise viewers → export → provenance → one-command stack.
- **Phase 1.5** (~25 d): BLAST+/HMMER + database registry, Infernal/T-Coffee, AB1 +
  chromatogram, dot plot + tree, GenBank/EMBL/PDB/mmCIF intake, resumable uploads, accession import.
- **Phase 2**: QC, short/long/spliced mapping, variant calling, genome browser, Kubernetes chart.
- **Phase 3**: single-cell, methylation, epigenomic, Hi-C, metagenomic pipelines.
- **Phase 4**: whole-genome, graph, structural alignment, assembly, scaling.

Restricted-licence engines (US-align, modkit, ViennaRNA-dependent features) are not bundled in
any phase. They are operator-installed out-of-tree plugins for licensees, and every run using one
records the licence acknowledgement in provenance.
