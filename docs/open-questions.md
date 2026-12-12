# Decisions

## Answered (12 Dec 2026)

| # | Decision | Consequence booked into the design |
|---|---|---|
| Q1 | **Application licence: Apache-2.0** | Permissive, patent grant; engines stay behind the process boundary so GPL tools do not affect our licence |
| Q2 | **Commercially distributable build** (taken as yes, because Q1 + the licence questions were kept) | No restricted-licence engine is bundled, offered as opt-in in the UI, or present in any distributed image. US-align, modkit and ViennaRNA are **absent**; operators who hold licences install them as out-of-tree plugins, and results record the acknowledgement |
| Q3 | **Keycloak bundled**, generic OIDC supported | Compose profile includes Keycloak with a realm import; air-gapped installs work |
| Q4 | **Kubernetes after the workstation** | Local executor for Phase 1, Helm chart in Phase 2; Slurm adapter deferred, not deleted |
| Q5 | **GPU: none in development** (M1 Pro, arm64) | CPU-only images; DeepVariant runs CPU in Phase 2; GPU node pool is an optional production extra. All Phase 1 images must be multi-arch (arm64 + amd64) |
| Q6 | **Phase 1 shortened** | ~37 person-days vertical slice; see `phase-1-plan.md`. Deferred list is explicit (BLAST/HMMER, Infernal/T-Coffee, AB1, dot plot/tree, extra formats, tus/imports) |

**Q2 is an assumption, not an explicit answer.** If commercial distribution is in fact *not*
planned, we can revisit adding academic-only tools as optional plugins — but nothing in Phase 1
depends on that, so no rework either way.

## Still open (non-blocking)

**Q7. BLAST databases.** Ship a small curated DB (a 16S rRNA DB, Swiss-Prot) so the demo works
offline, or require the operator to download `nt`/`nr`? *Default: ship small DBs (Phase 1.5);
large DBs installed by the operator with checksum verification.*

**Q8. Remote BLAST from the UI.** Convenient, but sends sequence to NCBI — a privacy question for
human data. *Default: off for `restricted` projects, explicit per-request confirmation naming the
data leaving the instance.*

**Q9. Retention default.** 365 days standard, 90 days restricted? *Default: 365, configurable,
legal hold supported.*

**Q10. Reference genomes to preload.** Viral/16S only, or human/mouse too? *Default: preload small
ones; human/mouse from signed offline packs.* (Nothing needed until Phase 2.)

**Q11. Direct-RNA modification detection in Phase 3** — depends on tools with unresolved licences
(modkit-class). *Default: capability slot reserved, no engine chosen.*

**Q12. Report branding.** Neutral SEQ-HELIX or white-label with your institute? *Default: neutral,
configurable via env.*

## Working assumptions

1. Single-tenant deployment, multi-project inside it.
2. Linux is the execution target; macOS is a first-class **development** target via Docker Desktop,
   arm64 native.
3. Inputs are FASTA/FASTQ up to 2 GB per file in Phase 1; no remote streaming.
4. References and search databases are operator-supplied or installed from signed packs; we do not
   redistribute NCBI BLAST databases.
5. Engines run unmodified; their published behaviour (including IUPAC ambiguities) is recorded, not
   "fixed".
6. English-only UI in Phase 1; i18n hooks present.
7. Research use only; no IVDR/MDR claims. Legal review of the RUO wording is yours before any
   public deployment.
