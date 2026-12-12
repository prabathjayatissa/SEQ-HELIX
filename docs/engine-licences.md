# Engine licence and maintenance review

This is the **licence register** for every third-party tool the platform invokes. It is a
blocking artefact: no engine enters `services/api/src/seqal/engines/` until its row here is
complete, its `LICENSE` file has been fetched, hashed and stored, and the `verified_on` date is
recorded in the engine manifest.

## How this was assessed

- Licence = the SPDX identifier of the upstream `LICENSE`/`COPYING` file at the pinned version.
  Where upstream uses a non-SPDX or custom licence, the terms are summarised.
- **Confidence**: `high` = well-known, stable, unambiguous; `medium` = believed correct but the
  upstream file must be re-read at pin time; `low` = must be resolved before adoption.
- Maintenance = release activity in the last 24 months and whether issues/PRs are answered.
  "Stable" means no releases but no known blockers.
- Commercial = can a commercial entity use **and redistribute** it. Note that the GPL does not
  restrict *use*; it restricts *distribution* of derived works. We invoke engines as separate
  processes, so GPL engines stay independent of our Apache-2.0 code — but if we ship a container
  image containing a GPL binary, we must supply the corresponding source for that binary and its
  licence text. This is handled by `deploy/images/` + a `SOURCE_OFFER.md` per image.

> **Status: provisional.** This table is the design-time review requested before coding. Final
> verification happens automatically in `scripts/verify_licences.py` at image-pin time; any
> mismatch fails CI.

## 1. Alignment and search engines

| Method | Engine | Licence (best current) | Commercial | Maintenance | Conf. | Verdict |
|---|---|---|---|---|---|---|
| Pairwise | **parasail** | BSD-3-Clause (Battelle) | Yes | Active | high | **Adopt** — primary pairwise engine |
| Pairwise (cross-check) | **EMBOSS** (`needle`/`water`/`stretcher`) | GPL-2.0 | Yes (use); GPL on redistribution | Maintenance mode | high | **Adopt as reference only** — used to cross-validate parasail in tests, not as default |
| MSA | **MAFFT** | BSD-3-Clause | Yes | Active | high | **Adopt** — default MSA |
| MSA | **MUSCLE v5** | GPL-3.0 (v3.8 was public domain) | Yes (use) | Active | high | **Adopt** — fast alternative |
| MSA | **Clustal Omega** | GPL-2.0 | Yes (use) | Stable/active | medium | **Adopt** — third opinion, large-N default when MAFFT memory is tight |
| MSA | **T-Coffee** | GPL-3.0 | Yes (use) | Low activity, slow | high | **Adopt, non-default**, cap ≤ 200 sequences |
| Codon-aware MSA | **MACSE** | CeCILL-2.1 (GPL-compatible copyleft) | Yes, with source-offer obligations | Active | medium | **Adopt** — only practical codon-aware MSA |
| RNA structure MSA | **Infernal** | BSD-3-Clause | Yes | Active | high | **Adopt** — covariance models |
| RNA structure MSA | **LocARNA** | GPL-3.0 (bundles/uses ViennaRNA) | **Depends on ViennaRNA** | Low activity | low | **Adopt only if ViennaRNA-free** — see §3.4 |
| DB search | **BLAST+** | Public domain (NCBI) | Yes | Active | high | **Adopt** — local DBs; remote URL API only for interactive single queries |
| DB search | **MMseqs2** | GPL-3.0 | Yes (use) | Very active | high | **Adopt** — fast default for large searches |
| DB search | **DIAMOND** | GPL-3.0 | Yes (use) | Active | medium | **Adopt** — protein searches |
| Profile/HMM | **HMMER** | BSD-3-Clause | Yes | Active | high | **Adopt** |
| Profile/HMM | **HH-suite** | GPL-3.0 | Yes (use) | Active | high | **Adopt, optional** — needs large DBs |
| Short-read DNA | **BWA-MEM2** | MIT | Yes | Active | high | **Adopt** — default short-read |
| Short-read DNA | **Bowtie2** | GPL-3.0 | Yes (use) | Active | high | **Adopt** — alternative, good for amplicon/ATAC |
| Long-read | **minimap2** | MIT | Yes | Very active | high | **Adopt** — default long-read + asm + splice |
| Long-read | **Winnowmap** (v2) | BSD-3-Clause | Yes | Low activity | medium | **Adopt, optional** — repetitive regions; verify licence text at pin |
| Spliced RNA | **STAR** | GPL-3.0 | Yes (use) | Active | high | **Adopt** — default spliced |
| Spliced RNA | **HISAT2** | GPL-3.0 | Yes (use) | Active | high | **Adopt** — lower memory alternative |
| Pseudoalignment | **salmon** | GPL-3.0 | Yes (use) | Active | high | **Adopt** |
| Pseudoalignment | **kallisto** | BSD-2-Clause | Yes | Active | medium | **Adopt** — verify at pin |
| Single-cell | **STARsolo** | GPL-3.0 (part of STAR) | Yes (use) | Active | high | **Adopt** |
| Methylation (bisulfite) | **Bismark** | GPL-3.0 | Yes (use) | Active | high | **Adopt** |
| Methylation (native/ONT) | **modkit** | ONT Public Licence v1.0 (non-OSI) | **No** | Active | low | **Excluded** — see §3.3 |
| WGA/synteny | **MUMmer4** (`nucmer`) | Artistic-2.0 / GPL mix | Yes (verify) | Low activity | medium | **Adopt with verification** |
| WGA/synteny | **minimap2** (`asm5/asm10`) | MIT | Yes | Very active | high | **Adopt** |
| WGA/synteny | **progressiveMauve** | GPL-2.0 | Yes (use) | **Unmaintained (last release 2015)** | high | **Replace** — see §3.2 |
| Graph/pangenome | **vg** | MIT | Yes | Very active | high | **Adopt** — `vg giraffe`, `vg mpmap` |
| Graph/pangenome | **GraphAligner** | MIT | Yes | Low (last release 2021) | medium | **Adopt, optional** — long-read graph alignment |
| 3D structure | **Foldseek** | GPL-3.0 | Yes (use) | Active | medium | **Adopt** — primary structural search |
| 3D structure | **US-align** | Proprietary: free for academic/non-profit, commercial licence required | **No** | Active | high | **Replace** — see §3.1 |

## 2. QC, downstream, viewers and runtime

| Method | Engine | Licence | Commercial | Maintenance | Conf. | Verdict |
|---|---|---|---|---|---|---|
| QC short reads | **FastQC** | GPL-3.0 | Yes (use) | Maintenance mode | high | Adopt |
| QC aggregation | **MultiQC** | GPL-3.0 | Yes (use) | Active | high | Adopt |
| Trimming short | **fastp** | MIT | Yes | Active | high | Adopt |
| Trimming short | **cutadapt** | MIT | Yes | Active | high | Adopt |
| QC long reads | **NanoPlot** | GPL-3.0 | Yes (use) | Active | high | Adopt |
| Filtering long | **Filtlong** | GPL-3.0 | Yes (use) | Active | high | Adopt |
| Sanger base-calling/trim | **AB1 parsing in-house (format reader)** + `phred` trimming recipe | Apache-2.0 (our code) | Yes | n/a | high | Adopt — format parsing, not an algorithm reimplementation |
| Variants | **bcftools** | MIT/Expat | Yes | Active | high | Adopt |
| Variants (SNV/indel) | **DeepVariant** | BSD-3-Clause | Yes | Active | high | Adopt (GPU optional) |
| Variants (SV) | **Sniffles2** | MIT | Yes | Active | high | Adopt |
| Alignment IO | **samtools/htslib** | MIT/Expat | Yes | Active | high | Adopt |
| Trees | **IQ-TREE 2** | GPL-2.0 | Yes (use) | Active | high | Adopt |
| Trees | **FastTree** | GPL-2.0 | Yes (use) | Stable | high | Adopt (fast/approx) |
| Assembly | **SPAdes** | GPL-2.0 | Yes (use) | Active | high | Adopt (phase 4) |
| Assembly | **Flye** | GPL-3.0 | Yes (use) | Active | high | Adopt (phase 4) |
| Assembly | **hifiasm** | MIT | Yes | Active | medium | Adopt (phase 4) |
| Genome browser | **igv.js** | MIT | Yes | Active | high | Adopt |
| 3D viewer | **Mol\*** | MIT | Yes | Active | high | Adopt |
| Pipelines | **Nextflow** | Apache-2.0 | Yes | Active | high | Adopt |
| Structure IO | **gemmi** | MPL-2.0 | Yes | Active | high | Adopt |
| BAM/CRAM/VCF | **pysam** | MIT | Yes | Active | high | Adopt |
| Seq IO | **Biopython** | BSD-3-Clause | Yes | Active | high | Adopt |
| FASTA index | **pyfaidx** | MIT | Yes | Active | high | Adopt |

## 3. Engines that must be replaced

### 3.1 US-align — blocking for commercial distribution
US-align (and TM-align, MM-align) are distributed by the Zhang Lab free for academic and
non-profit use; **commercial use requires a paid licence**, and the source is not under an
open-source licence. It cannot ship as a default engine in a platform that may be deployed
commercially, and its presence in a container would mislead users about their rights.

**Replacement plan**
- Primary: **Foldseek** (`structurealign` / TM-score mode) for structural similarity search and
  pairwise superposition scoring.
- Superposition/RMSD for viewer display: **OpenStructure** (`ost`, LGPL-2.1) or BioJava's
  structure-alignment module (LGPL-2.1), both permissively redistributable.
- **US-align ships nowhere**: no adapter, no image, no UI entry point in this distribution. A
  licensee may install an out-of-tree plugin from a locally signed directory; that path is
  documented for operators and never advertised in the product. Provenance records the licence
  acknowledgement if such a plugin is ever used.
- Report both TM-score (Foldseek) and RMSD (OpenStructure) in the pairwise structure view so
  numbers are traceable to the engine that produced them.

### 3.2 progressiveMauve — unmaintained, superseded
Last release 2015, GPL-2.0, Java, no upstream fixes for modern inputs, and it is the weakest link
in whole-genome comparison accuracy.

**Replacement plan**
- Synteny/structural variation between assemblies: **SyRI** (MIT) + **plotsr** (MIT) on top of
  minimap2 alignments.
- Whole-genome MSA (if truly needed): **Cactus** (BSD-3-Clause) or `wfmash` + `seqwish`.
- Remove progressiveMauve from the UI entirely rather than offering a broken option.

### 3.3 modkit — excluded from the distribution
`nanoporetech/modkit` is distributed under the Oxford Nanopore Technologies Public Licence,
which is not OSI-approved and carries commercial-use conditions. Because this build is
commercially distributable, modkit is **not shipped and not offered**:
- the native-methylation path is absent from the product, not merely disabled;
- the supported implementation reads `MM`/`ML` tags with **pysam** (MIT) and reports per-site
  modification fractions using the ONT tag specification (spec-defined decoding, not an algorithm
  reimplementation);
- **f5c** (MIT) is evaluated as the CpG aggregation engine when Phase 3 methylation work starts.

### 3.4 ViennaRNA dependency (affects LocARNA and any RNA-folding feature)
ViennaRNA is free for academic use but **commercial use requires a licence** from the University
of Vienna.

**Handling**
- LocARNA ships only if it can be built and validated without ViennaRNA (verified at pin); if it
  cannot, LocARNA is excluded too and covariance-model MSA stays with **Infernal** (BSD-3).
- No ViennaRNA-based secondary-structure prediction is added. Should one be needed later, it
  follows the US-align rule: out-of-tree, undocumented in-product, licence-acknowledged.

## 4. Licence risks and how they are handled

| Risk | Impact | Handling |
|---|---|---|
| GPL engines (Bowtie2, STAR, HISAT2, salmon, Bismark, FastQC, MultiQC, T-Coffee, Clustal Omega, HH-suite, MMseqs2, DIAMOND, SPAdes, Flye, MUSCLE v5, Foldseek) | Redistribution obligations for the containers, not for our code | Separate image per engine, unmodified binaries, `SOURCE_OFFER.md` + licence text + build recipe in each image; app code stays Apache-2.0 |
| **Restricted engines: US-align, modkit, ViennaRNA** | Cannot be distributed commercially | **Absent from every image, route and UI string.** Out-of-tree, operator-installed plugins for licensees only; provenance records the acknowledgement |
| EMBOSS GPL-2 | Same as GPL | Test-oracle only |
| MACSE CeCILL | Copyleft; source offer | Unmodified binary in its own image |
| MUMmer4 mixed Artistic/GPL | Ambiguity | Pin and record exact `LICENSE`; if mixed, isolate image and treat as GPL |
| Winnowmap, kallisto, hifiasm, DIAMOND, Foldseek, Clustal Omega | Medium-confidence licences | `verify_licences.py` blocks the pin if SPDX differs from this table |
| NCBI `nt`/`nr`, Pfam/InterPro, PDB, AlphaFold DB | Database terms, not code | Per-database `TERMS.md` shown at install; no redistribution of NCBI BLAST DBs in images — downloaded by the operator |
| Reference genomes (UCSC hg38, Ensembl, GENCODE) | Usage/attribution terms | Reference manager records source URL, licence and attribution; UI shows attribution next to results |
| NCBI BLAST remote API | Usage policy (rate limits, no bulk) | Interactive only, ≤ 1 query/minute/user, queued bulk rejected with an explanation |
| DeepVariant model files | Model licence separate from code | Pin model version + licence in provenance |

## 5. Actions at engine pin time (enforced by CI)

1. Fetch upstream `LICENSE` at the pinned tag; compute SHA-256; store in
   `services/api/src/seqal/engines/<id>/LICENSE.<spdx>.<sha256>`.
2. Compare SPDX and `commercial_ok` with this table; mismatch fails the build.
3. Record `citation`, `homepage`, `source_url`, `source_tarball_sha256` in the manifest.
4. Record the container digest in `deploy/images/versions.lock`.
5. Regenerate `docs/engine-licences.generated.md` from manifests so this document cannot drift
   from reality (this file remains the human-reviewed source of decisions).

## 6. Summary

- **Adopt as-is (high confidence, permissive):** parasail, MAFFT, Infernal, BLAST+, HMMER,
  BWA-MEM2, minimap2, samtools/htslib, fastp, cutadapt, DeepVariant, Sniffles2, vg, igv.js,
  Mol\*, Nextflow, gemmi, pysam, Biopython, pyfaidx.
- **Adopt under GPL with container-isolation + source offer:** MUSCLE v5, Clustal Omega,
  T-Coffee, HH-suite, MMseqs2, DIAMOND, Bowtie2, STAR, HISAT2, salmon, STARsolo, Bismark,
  FastQC, MultiQC, NanoPlot, Filtlong, IQ-TREE 2, FastTree, SPAdes, Flye, Foldseek, MACSE.
- **Adopt with verification at pin:** Winnowmap, kallisto, hifiasm, MUMmer4, LocARNA (LocARNA only
  if it builds without ViennaRNA).
- **Replace:** US-align (→ Foldseek + OpenStructure), progressiveMauve (→ SyRI/plotsr, Cactus).
- **Excluded from this distribution:** modkit, US-align, ViennaRNA and anything that depends on them.

Phase 1 needs only parasail, EMBOSS (test oracle), MAFFT and MUSCLE v5 — all adoptable today, with
multi-arch CPU images and no restricted licences anywhere in the build.
