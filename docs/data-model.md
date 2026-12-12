# Data model

PostgreSQL 16 is the metadata source of truth. Sequence payloads never live in the database —
only object keys, checksums and typed metadata. All tables are project-scoped where they hold
user data, with PostgreSQL row-level security (RLS).

## 1. Entity overview

```
User ──< Membership >── Project ──< Project
                          │  ├──< FileObject ──< Dataset
                          │  ├──< Run ──< Job ──< Artifact ──< ArtifactLink
                          │  ├──< Preset
                          │  ├──< AuditEvent
                          │  └──< Quota
Reference (instance-wide, versioned) ──< ReferenceIndex
Database  (instance-wide, versioned) ──< DatabaseFile
Run ──> RunInput (file/reference/database)   Run ──> Provenance (1:1)
```

Key invariant: a `Run` is immutable once terminal. Any change of inputs, parameters or versions
produces a new `Run`; `Run.parent_run_id` records the re-run lineage.

## 2. Core tables (DDL sketch)

```sql
create table app_user (
  id            uuid primary key default gen_random_uuid(),
  issuer        text not null,              -- OIDC iss
  subject       text not null,              -- OIDC sub
  email         citext,
  display_name  text,
  is_instance_admin boolean not null default false,
  created_at    timestamptz not null default now(),
  disabled_at   timestamptz,
  unique (issuer, subject)
);

create table project (
  id            uuid primary key default gen_random_uuid(),
  slug          text not null unique,
  name          text not null,
  description   text,
  sensitivity   text not null default 'standard'
                check (sensitivity in ('standard','restricted')),
  ruo_ack_by    uuid references app_user(id),
  ruo_ack_at    timestamptz,
  retention_days int,                        -- null = instance default
  created_by    uuid not null references app_user(id),
  created_at    timestamptz not null default now(),
  deleted_at    timestamptz
);

create table membership (
  project_id uuid not null references project(id) on delete cascade,
  user_id    uuid not null references app_user(id) on delete cascade,
  role       text not null check (role in ('viewer','analyst','project_admin')),
  created_at timestamptz not null default now(),
  primary key (project_id, user_id)
);

-- Content-addressed blob reference; identical uploads are stored once.
create table file_object (
  id            uuid primary key default gen_random_uuid(),
  project_id    uuid not null references project(id) on delete cascade,
  sha256        char(64) not null,
  size_bytes    bigint not null check (size_bytes >= 0),
  object_key    text not null,              -- projects/{project_id}/blobs/{sha256}
  format        text not null,              -- fasta|fastq|ab1|genbank|embl|bam|cram|sam|vcf|bed|gff3|gtf|pdb|mmcif
  compression   text not null default 'none'
                check (compression in ('none','gzip','bgzf')),
  molecule      text check (molecule in ('dna','rna','protein','mixed','unknown')),
  platform      text,                        -- sanger|illumina|mgi|iontorrent|pacbio_clr|pacbio_hifi|ont_dna|ont_cdna|ont_drna
  n_records     bigint,
  total_bases   bigint,
  original_name text,
  uploaded_by   uuid not null references app_user(id),
  created_at    timestamptz not null default now(),
  deleted_at    timestamptz,
  unique (project_id, sha256)
);

create table dataset (                       -- logical grouping: sample + assay + layout
  id           uuid primary key default gen_random_uuid(),
  project_id   uuid not null references project(id) on delete cascade,
  name         text not null,
  assay        text,                         -- wgs|wes|panel|amplicon_16s|amplicon_its|viral|metagenome|cfdna|
                                             -- rna_bulk|rna_small|rna_isoform|scrna|spatial|
                                             -- methylation|chip_aftersq|atac|cutchrun|hic|other
  layout       text check (layout in ('single','paired','long','assembly','protein')),
  platform     text,
  reference_id uuid references reference(id),
  metadata     jsonb not null default '{}'::jsonb,
  created_at   timestamptz not null default now(),
  deleted_at   timestamptz
);

create table dataset_file (
  dataset_id uuid not null references dataset(id) on delete cascade,
  file_id    uuid not null references file_object(id) on delete restrict,
  role       text not null check (role in ('reads','mate','reference','annotation','variants','structure')),
  primary key (dataset_id, file_id, role)
);

create table reference (                      -- instance-wide, admin-managed
  id           uuid primary key default gen_random_uuid(),
  name         text not null,                 -- e.g. GRCh38.p14, GRCm39, TAIR10
  species      text,
  source       text not null,                 -- URL / bundle id
  build        text not null,
  sha256_fasta char(64) not null,
  object_key   text not null,
  annotation_file_id uuid references file_object(id),
  created_at   timestamptz not null default now(),
  deprecated_at timestamptz,
  unique (name, build)
);

create table reference_index (                -- one row per engine-specific index set
  id            uuid primary key default gen_random_uuid(),
  reference_id  uuid not null references reference(id) on delete cascade,
  engine_id     text not null,                -- bwa-mem2|bowtie2|star|hisat2|minimap2|bismark|...
  engine_version text not null,
  params_hash   char(64) not null,
  object_prefix text not null,
  size_bytes    bigint,
  created_at    timestamptz not null default now(),
  unique (reference_id, engine_id, engine_version, params_hash)
);

create table database (                       -- BLAST db, HMM profile set, DIAMOND db, HH-suite db
  id        uuid primary key default gen_random_uuid(),
  kind      text not null check (kind in ('blastn','blastp','blastx','tblastn','diamond','hmmer','hhsuite','foldseek')),
  name      text not null,                    -- nt, nr, swissprot, Pfam-A, PDB100
  release   text not null,
  object_prefix text not null,
  sha256_manifest char(64) not null,
  created_at timestamptz not null default now(),
  unique (kind, name, release)
);

create table run (
  id             uuid primary key default gen_random_uuid(),
  project_id     uuid not null references project(id) on delete cascade,
  parent_run_id  uuid references run(id),
  engine_id      text not null,
  engine_version text not null,
  pipeline_id    text,                        -- for multi-step Nextflow runs
  status         text not null default 'queued'
                 check (status in ('queued','admitted','running','succeeded','failed','cancelled')),
  executor       text not null,
  params         jsonb not null,               -- normalised, schema-validated
  params_hash    char(64) not null,
  preset_id      uuid references preset(id),
  recommendation jsonb,                        -- what the advisor proposed + why
  override_reason text,
  resource_request jsonb not null,
  resource_used  jsonb,
  reproduction_drift boolean not null default false,
  error          jsonb,                        -- {code, message, hint, engine_stderr_tail}
  created_by     uuid not null references app_user(id),
  created_at     timestamptz not null default now(),
  started_at     timestamptz,
  finished_at    timestamptz
);
create index on run (project_id, created_at desc);
create index on run (status) where status in ('queued','admitted','running');

create table job (                             -- one engine invocation inside a run
  id          uuid primary key default gen_random_uuid(),
  run_id      uuid not null references run(id) on delete cascade,
  step        text not null,                   -- detect|qc|align|sort|index|call|tree|export
  engine_id   text not null,
  argv        jsonb not null,                  -- exact argv (auditable, no secrets)
  exit_code   int,
  status      text not null,
  started_at  timestamptz,
  finished_at timestamptz,
  log_key     text
);

create table run_input (
  run_id     uuid not null references run(id) on delete cascade,
  role       text not null,                   -- query|target|reads|mate|annotation|reference|database
  file_id    uuid references file_object(id),
  reference_id uuid references reference(id),
  database_id uuid references database(id),
  sha256     char(64) not null,                -- copied at run time (immutable evidence)
  primary key (run_id, role, sha256)
);

create table artifact (
  id          uuid primary key default gen_random_uuid(),
  run_id      uuid not null references run(id) on delete cascade,
  role        text not null,                   -- alignment|msa|tree|variants|coverage|consensus|counts|report|log|index
  format      text not null,                   -- sam|bam|cram|paf|maf|a3m|fasta|clustal|stockholm|phylip|newick|vcf|bed|bigwig|csv|png|svg|pdf
  object_key  text not null,
  size_bytes  bigint not null,
  sha256      char(64) not null,
  metadata    jsonb not null default '{}'::jsonb,  -- identity, gaps, score, evalue, n_records, ...
  created_at  timestamptz not null default now()
);
create index on artifact (run_id, role);

create table provenance (                     -- 1:1 with run, immutable
  run_id       uuid primary key references run(id) on delete cascade,
  document     jsonb not null,                -- full record, see §4
  document_sha256 char(64) not null,
  ro_crate_key text,
  created_at   timestamptz not null default now()
);

create table preset (
  id          uuid primary key default gen_random_uuid(),
  project_id  uuid references project(id) on delete cascade,  -- null = built-in
  engine_id   text not null,
  name        text not null,
  description text,
  params      jsonb not null,
  is_public   boolean not null default true,
  created_by  uuid references app_user(id)
);

create table quota (
  project_id uuid primary key references project(id) on delete cascade,
  max_storage_bytes bigint not null,
  max_cpu int not null,
  max_ram_gb int not null,
  max_runtime_minutes int not null,
  max_concurrent_runs int not null,
  max_upload_bytes bigint not null
);

create table audit_event (
  id          bigint generated always as identity primary key,
  occurred_at timestamptz not null default now(),
  actor_id    uuid references app_user(id),
  actor_kind  text not null check (actor_kind in ('user','api_key','system','anonymous')),
  project_id  uuid references project(id),
  action      text not null,                  -- file.download|run.create|run.cancel|project.delete|...
  object_type text,
  object_id   text,
  ip          inet,
  user_agent  text,
  detail      jsonb not null default '{}'::jsonb,
  prev_hash   char(64),
  hash        char(64) not null                -- sha256(prev_hash || canonical_row)
);
```

### RLS pattern

```sql
alter table file_object enable row level security;
create policy file_object_project_isolation on file_object
  using (project_id in (select project_id from membership where user_id = current_setting('seqal.user_id')::uuid));
```

The API sets `seqal.user_id` per transaction. `audit_event`, `reference`, `database` are
instance-scoped and restricted to `instance_admin` plus read-only service roles.

## 3. Object storage layout

```
s3://seqal/
  projects/{project_id}/blobs/{sha256}                  # deduplicated uploads
  projects/{project_id}/runs/{run_id}/work/**           # transient workdir (cleaned on success)
  projects/{project_id}/runs/{run_id}/out/{artifact_id}/{filename}
  projects/{project_id}/runs/{run_id}/provenance.json
  refs/{reference_id}/{build}/genome.fa{,.fai}
  refs/{reference_id}/{build}/indexes/{engine}/{version}/{params_hash}/
  dbs/{kind}/{name}/{release}/
  exports/{project_id}/{export_id}/{filename}
```

- Bucket versioning off, lifecycle rules on (transient workdirs expire after 7 days).
- All writes server-side with checksum verification; signed URLs are short-lived and
  project-scoped.
- Range requests are proxied through the API for restricted projects so no direct URL leaks.

## 4. Provenance document (shape)

```json
{
  "schema": "seqal.provenance/1",
  "run_id": "…",
  "application": { "version": "0.1.0", "git_commit": "…", "image_digest": "sha256:…" },
  "engine": { "id": "minimap2", "version": "2.28-r1209", "container": "sha256:…",
              "citation": "Li 2018", "licence": "MIT" },
  "parameters": { "preset": "map-hifi", "secondary": "no", "threads": 8 },
  "parameters_sha256": "…",
  "inputs": [
    { "role": "query",  "file_id": "…", "sha256": "…", "size": 12345678, "format": "fastq.gz" },
    { "role": "target", "reference_id": "…", "build": "GRCh38.p14", "sha256": "…" }
  ],
  "executor": { "kind": "local", "host": "…", "cpu": 8, "ram_gb": 16 },
  "recommendation": { "engine": "minimap2", "preset": "map-hifi", "why": "…", "overridden": false },
  "timing": { "created": "…", "started": "…", "finished": "…", "wallclock_s": 412 },
  "outputs": [ { "artifact_id": "…", "role": "alignment", "format": "bam", "sha256": "…", "size": 9876543 } ],
  "status": "succeeded",
  "ruo": true
}
```

Immutable fields: engine version, container digest, parameters, input checksums, reference build.
The document hash is stored alongside and re-verified on read; a mismatch is surfaced as an
integrity warning.

## 5. Retention and erasure

- Project default retention (configurable, e.g. 365 days) drives a nightly sweeper that deletes
  blobs, artifacts, workdirs and cache entries, then writes `retention.purge` audit events.
- User-initiated delete = soft delete (30-day bin) then hard delete. Hard delete removes objects
  and rows; `audit_event` retains only hashes and IDs (no sequence, no filenames).
- Legal hold flag on `project` blocks the sweeper and is itself audited.
- Export bundle (`GET /projects/{id}/export`) yields files + provenance + manifest for portability.
