# SEQ-HELIX user guide (Phase 1)

SEQ-HELIX is a research-use sequence alignment workspace developed by Dr Prabath Jayathissa at
the University of Applied Sciences Technikum Wien. This guide walks through the Phase 1
flow: **input → detection → configure → results → export**, and explains what each number
means. It is not a clinical tool.

Open the UI at <http://127.0.0.1:8010> after `bin/seqal up`.

## 0. If the server requires an API key

When the deployment runs with `SEQAL_AUTH_MODE=api_key`, the UI asks for a key: use the
**API key** button in the header, paste the key, and choose **Save & reload**. The key is kept
in this browser's local storage and sent as an `X-API-Key` header (including for the live
progress stream). **Clear** removes it.

## 1. Add sequences

Three ways to provide input:

1. **Paste** FASTA or FASTQ into the editor (at least two sequences).
2. **Drop or choose a file** — `.fa`, `.fasta`, `.fna`, `.faa`, `.fq`, `.fastq`, optionally
   `.gz`.
3. **Pick an example** — bundled real data: human/mouse haemoglobin proteins and mRNAs
   (UniProt / NCBI RefSeq). Selecting an example loads it in the editor and runs detection.

Limits in the default configuration: 2 GB per upload, 5,000 sequences, 40,000,000 alignment
cells (rows × columns), 30 minutes per run. These are deployment settings; see
[deployment.md](deployment.md).

Click **Detect & continue**.

## 2. Review detection

SEQ-HELIX reports what it found, with evidence:

* **Format** — FASTA or FASTQ (gzip noted separately).
* **Molecule** — DNA, RNA, protein or mixed. Detection is conservative and deterministic;
  amino-acid-only residues (E, F, I, L, P, Q, Z, J, O, U as applicable) imply protein.
* **Lengths / total residues** — minimum–maximum and total, in bp or aa.
* **Platform guess** — a heuristic hint (Sanger/amplicon, Illumina-like, long-read). It is
  informational only and never changes the algorithm.
* **Ambiguity** — IUPAC codes are detected and recorded; the pairwise engine scores ambiguous
  nucleotides as a match when their base sets intersect.

The **recommendation** explains *why* an engine and preset are suggested:

| Input | Recommended default | Reason |
|---|---|---|
| 2 proteins | parasail global, BLOSUM62, 11/1 | standard end-to-end protein comparison |
| 2 nucleotides of similar length | parasail global, match 2 / mismatch −1, 5/2 | explicit end-to-end score |
| 2 nucleotides with >2.5× length difference | parasail local | find the shared region instead of forcing gaps |
| ≥3 sequences | MAFFT `--auto` | picks FFT-NS-2/L-INS-i/G-INS-i from input size |

Alternatives (e.g. MUSCLE as a second opinion) are listed but never run automatically.

## 3. Configure

* **Engine cards** show pinned and resolved versions and licence. Engines that cannot handle
  the current sequence count (e.g. MAFFT with two sequences) are disabled, with the reason in
  the tooltip.
* **Preset** selects a documented parameter set. You can then edit individual parameters
  (mode, matrix, gap penalties, alphabet, MAFFT strategy/threads, MUSCLE threads).
* **Override reason** is required if you pick a different engine than recommended. It is
  written into the provenance record so the decision is auditable.

Click **Run alignment**. The job is queued in-process and progress is streamed (SSE) with
percentage and stage messages.

## 4. Read the results

### Pairwise (parasail)

The viewer shows both sequences with gap columns and a midline (`|` match, `·` mismatch,
blank gap). Above it:

* **Score** — the engine's raw score under the displayed matrix and penalties.
* **Identity** — identical columns ÷ aligned columns (gaps included).
* **Identity (no gaps)** — identical columns ÷ columns where both rows have a residue.
* **Gap columns**, **lengths**, **mode**, **matrix**, **engine version**.
* **E-value** — reported as *not computed* because parasail does not compute E-values. SEQ-HELIX
  never invents one. The `evalue_note` field states this in the metrics artifact.
* **Mode note** — for `overlap`, the note records that parasail 1.3.4 has no dedicated overlap
  kernel and the semi-global kernel was used.

The metrics JSON also contains the CIGAR string, aligned coordinate ranges (0-based,
half-open) and the exact identity definitions.

### MSA (MAFFT / MUSCLE)

The MSA viewer is a virtualised canvas: only visible windows are fetched, so large alignments
stay responsive.

* Rows are sequences, columns are alignment positions; the ruler shows 1-based column numbers.
* The **conservation strip** height is the majority non-gap residue frequency per column
  (gaps ignored); the **consensus row** shows the majority base/residue when its frequency is
  ≥50%, otherwise `N`/`X`.
* **Chemistry**, **Clustal** and **Identity** colour schemes.
* Scroll horizontally/vertically; chunks load on demand.

**Alignment summary** reports rows, columns, variable sites, overall gap fraction, molecule and
per-sequence identity to the consensus (with sequence names). The summary JSON holds the full
consensus, per-column conservation and gap arrays, and states the conservation definition.

## 5. Export

Every export is rendered from the stored alignment artifact, not recomputed:

| Format | Use |
|---|---|
| FASTA | portable aligned sequences (gaps preserved) |
| Clustal / Stockholm / PHYLIP | downstream phylogenetics tools |
| CSV | per-sequence length, gaps, aligned sequence |
| SVG / PNG | figures; raster limited to 12,000 px per edge |
| PDF | paginated A4 landscape, columns and rows wrapped; RUO label on each page |

Large alignments may be rejected for PNG/SVG/PDF with a clear limit message; use text formats
or the interactive viewer instead.

## 6. Provenance and reproducibility

The **Provenance** panel shows the signed-off record for the run:

* engine id, pinned version and resolved version;
* exact argv (for CLI engines), executable SHA-256, exit code, duration;
* parameters and their SHA-256 (canonical JSON, order-independent);
* inputs and outputs with SHA-256 and sizes;
* the engine recommendation captured at run time and any override reason;
* executor (host, platform, Python) and timings;
* the provenance document SHA-256.

**Download JSON** gives the full record. **Re-run with same settings** creates a new run with
the same inputs and parameters, linked to the parent run, and records it in the audit log.

## 7. Recent runs and history

The right-hand list shows the latest runs with status. Click a run to open it: successful runs
load their artifacts; queued/running runs resume progress display; failed runs show the error,
hint and engine stderr.

## 8. Accessibility

* Semantic headings, labelled controls, visible focus outlines, ≥4.5:1 text contrast.
* The MSA canvas has an accessible name describing rows and columns; text exports provide the
  same data non-visually.
* Motion respects `prefers-reduced-motion`.
* Status is conveyed by text (and colour), not colour alone.

## 9. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Engine card says *unavailable* | Executable missing or not runnable. Run `bin/seqal doctor`. |
| `input.too_few` | Pairwise engines need exactly 2 sequences; MSA engines need 3 (MAFFT) / 2 (MUSCLE). |
| `quota.exceeded` | Rows × columns over the configured limit. Subset the input or raise `SEQAL_MAX_ALIGNMENT_CELLS`. |
| Run fails with engine stderr | Open the failed run; inspect the stderr block and the engine log artifact. |
| PNG/SVG/PDF export rejected | Alignment too large for an image. Export FASTA/CSV or view it interactively. |
| UI shows "web bundle missing" | Build it with `bin/seqal build`, then restart. |

## 10. Scope and safety

Phase 1 supports only the operations listed above. Not available yet: database searches
(BLAST+/HMMER), structure alignment, chromatogram handling, trees/dot plots, accession import,
resumable uploads, and sign-in beyond the optional shared API key (Keycloak is not wired in
yet). Results are for research use only.
