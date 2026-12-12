# Phase 1 (short) — paste → align → inspect → export

Phase 1 is now the **smallest end-to-end vertical slice that satisfies the acceptance
criteria**: real engine, real provenance, real export, one command to start. Everything else
moves to Phase 1.5 or later, still behind the same plugin interface.

Target: **~37 person-days** (≈ 4 weeks for two developers), down from ~60.

Decision record for this change: Apache-2.0 application licence · commercially distributable
build · Keycloak bundled · Kubernetes after workstation · no NVIDIA GPU in development
(M1 Pro, arm64, CPU-only). See `open-questions.md`.

## 1. In scope

| Area | Phase 1 deliverable |
|---|---|
| Intake | Paste (≤ 20 Mchar), drag-and-drop / multipart upload with streaming checksum (≤ 2 GB), plain or gzip. Formats: **FASTA, FASTQ** (nucleotide and protein), IUPAC accepted. |
| Detection | Format by magic bytes + parser probe; molecule (DNA/RNA/protein/mixed); alphabet validation; record count, length min/max/mean/N50; platform fingerprint (AB1-free: length/quality/header heuristics only); assay hint left null unless unambiguous. |
| Recommendation | Engine + preset + `why` + warnings + one alternative, for pairwise and MSA only. Override + reason recorded. |
| Pairwise | **parasail** — global, local, semi-global, overlap; affine gaps; DNA/RNA (match/mismatch or matrix) and protein (BLOSUM62/PAM); IUPAC handling declared per mode. EMBOSS `needle`/`water` runs **only in the test harness** as an independent oracle. |
| MSA | **MAFFT** (auto, FFT-NS-2, L-INS-i) and **MUSCLE v5**. Server-side alignment, windowed delivery. |
| Viewers | **MSA**: virtualised canvas renderer, conservation track, consensus, sequence logo, colour schemes (nucleotide, ClustalX, identity, hydrophobicity). **Pairwise**: identity, similarity, gaps, score, and E-value only where an engine computes one (parasail does not — the field says "not applicable"). |
| Export | FASTA, Clustal, Stockholm, PHYLIP, CSV, SVG, PNG, PDF. Viewer and export share one code path. |
| Provenance | Immutable record per run, "how this was made" panel, JSON download, one-click re-run with drift detection. |
| Platform | Compose stack (Postgres + Redis + MinIO + Keycloak + API + worker + web), RLS project isolation, OIDC auth, quotas for the two run types, audit log, RUO labelling, WCAG 2.1 AA on every Phase 1 screen, OpenAPI + CLI. |

## 2. Deferred — Phase 1.5 (≈ 25 further days), unchanged design

| Deferred item | Why it can wait |
|---|---|
| BLAST+/HMMER search, database registry, remote BLAST | Needs DB packs, schedules and a large-file story; not required to prove the architecture |
| Infernal, T-Coffee, Clustal Omega | MAFFT + MUSCLE already exercise the plugin interface; these are adapters + tests only |
| Sanger AB1 parsing + chromatogram viewer | Self-contained viewer feature; no dependency on alignment core |
| Dot plot, tree viewer (+ tree building) | Pure visualisation, added after MSA data model is stable |
| GenBank, EMBL, PDB, mmCIF intake | Converters, not architecture; PDB also needs Mol\* |
| SAM/BAM/CRAM/VCF/BED/GFF intake | Only meaningful once mapping/variants exist (phase 2) |
| Resumable tus upload, URL fetch, accession import (NCBI/ENA/UniProt/PDB) | Nice-to-have for demos; 2 GB multipart is enough for Phase 1 |
| Remote/offline export bundles, webhooks, project-level ACLs beyond viewer/analyst/admin | Operational features, not alignment capability |

Nothing deferred changes the data model, the API shape or the engine interface — deferred items
land as new adapters/routes/views.

## 3. Engines shipped

**parasail** (pairwise), **MAFFT** and **MUSCLE v5** (MSA). **EMBOSS** runs in CI only, as the
independent oracle. No restricted-licence tool is present: no US-align, no modkit, no ViennaRNA.

## 4. Workstreams and effort

| # | Workstream | Contents | Est. |
|---|---|---|---|
| 0 | Foundations | compose stack, migrations, RLS, Keycloak wiring, storage, OpenAPI codegen, CI | 4 d |
| 1 | Intake | paste + multipart upload, checksum, gzip, FASTA/FASTQ probe, validation messages | 3 d |
| 2 | Detection + advisor | alphabet/molecule/length stats, platform heuristics, pairwise/MSA rules + explanations | 3 d |
| 3 | Engine framework | manifest schema, adapter protocol, argv renderer, resource estimation, local executor, version capture, minimal Redis queue + SSE | 5 d |
| 4 | Pairwise | parasail adapter across 4 modes × 2 alphabets × matrices, metric extraction | 3 d |
| 5 | MSA | MAFFT + MUSCLE adapters, `.sx` window/annotation cache | 3 d |
| 6 | Viewers | MSA canvas viewer + pairwise view (highest-risk item; timeboxed) | 7 d |
| 7 | Export | 8 renderers, queued job, signed delivery | 2 d |
| 8 | Provenance | record builder, hashing, panel, rerun + drift diff | 2 d |
| 9 | Hardening | a11y audit, E2E, error catalogue, docs, 3 example datasets | 5 d |
| | **Total** | | **~37 d** |

## 5. Acceptance criteria → test evidence

| Criterion | Evidence |
|---|---|
| Paste ≥ 2 sequences, align, view, export, no commands | Playwright: paste FASTA → accept recommendation → run → MSA view → export Clustal → structural check of the file |
| Results match the engine with identical parameters | `tests/equivalence/`: adapter argv is captured, the same argv is executed against the raw binary in the pinned image, outputs compared. Byte-identical for parasail/MAFFT (fixed threads); normalised-FASTA + metric equality for MUSCLE. EMBOSS cross-check on 50 curated pairs with expected identity/gap counts. |
| Every result shows full provenance | Schema assertion on `provenance.json` for every successful run; UI panel test; tamper test triggers an integrity warning |
| One documented command starts the app | Clean-machine CI on **Linux amd64 and macOS arm64**: `./bin/seqal up` → health → seeded example → E2E smoke |
| No shell injection | 1 000 hostile parameter payloads; `shell=False` assertion; argv snapshot test per engine |
| Accessibility | axe-core clean on all Phase 1 routes; keyboard-only paste → align → export |
| RUO | Banner, first-run acknowledgement, `ruo: true` in payloads and PDF/SVG footers |

## 6. Test datasets (`data/examples/`, licence-checked, committed)

| Dataset | Use | Terms |
|---|---|---|
| HBB exon fragments, 6 short human sequences | pairwise (global/local), MSA | GenBank public record; attribution file |
| 16S rRNA V3–V4 subset, 12 reads + 2 references | MSA, identity/gap metrics | public 16S record; attribution file |
| Haemoglobin α/β protein pair | pairwise protein, BLOSUM62, matrix handling | UniProt CC BY 4.0 |

Hand-written 5–20 residue fixtures are marked as fixtures and are never presented as analyses.

## 7. Error catalogue (Phase 1)

`input.empty` · `input.too_large` · `format.mismatch` · `format.unsupported` (names the phase it
arrives in) · `alphabet.invalid` · `alphabet.mixed` · `fasta.duplicate_ids` · `fasta.no_records` ·
`pair.not_two_sequences` · `msa.too_few_sequences` · `params.unknown_key` · `params.out_of_range` ·
`engine.failed` (stderr tail + hint) · `engine.version_mismatch` · `quota.exceeded` ·
`run.cancelled` · `export.failed`.

Each has a title, cause, hint and, where possible, a one-click fix.

## 8. Single-command startup

```bash
./bin/seqal up
```

Verifies Docker/Compose, generates secrets on first run, pulls pinned images, starts the stack,
migrates, seeds presets + example data, waits for health, prints URL and admin bootstrap
instructions. `--prod` adds TLS and Keycloak realm import. `down`, `logs`, `migrate`, `test`,
`doctor` complete the surface. All Phase 1 images are multi-arch (arm64 + amd64) so the
developer's M1 Pro runs natively — no emulation.

## 9. Definition of done

- [ ] Every acceptance criterion has automated evidence in CI.
- [ ] Licence register updated; hashes recorded for parasail, MAFFT, MUSCLE v5.
- [ ] OpenAPI published; CLI generated and smoke-tested.
- [ ] README, user guide, API guide, deployment guide complete, with RUO notice.
- [ ] No mocked result path remains (`grep` gate for `mock`/`TODO` in result code).
- [ ] Clean-machine run on macOS arm64 and Linux amd64 with the documented command.
- [ ] axe clean, dependency scan clean, no restricted-licence artefacts in images.

## 10. Explicit non-goals for Phase 1

QC engines, mapping, variant calling, genome browser, single-cell, methylation, Hi-C,
metagenomics, assembly, graph/structural alignment, Sanger traces, BLAST/HMMER, clinical
reporting, multi-tenant SaaS.
