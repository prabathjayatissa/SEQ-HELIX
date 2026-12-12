# Bundled example datasets

These files are real public sequences, used by the UI's **Example datasets** and by the test
suite. They are not synthetic and are not mocked results.

| File | Records | Source | Retrieved |
|---|---|---|---|
| `hemoglobin_proteins.faa` | 4 | UniProtKB: P68871 (HBB_HUMAN), P02088 (HBB1_MOUSE), P69905 (HBA_HUMAN), P01942 (HBA_MOUSE) | 2026-12-12 |
| `hemoglobin_beta_pair.faa` | 2 | UniProtKB P68871, P02088 | 2026-12-12 |
| `hemoglobin_mrna.fna` | 3 | NCBI RefSeq: NM_000518.5 (HBB, human), NM_008220.5 (Hbb-bt, mouse), NM_000558.5 (HBA1, human) | 2026-12-12 |
| `hbb_mrna_pair.fna` | 2 | NCBI RefSeq NM_000518.5, NM_008220.5 | 2026-12-12 |

Retrieval commands:

```bash
# UniProt
curl -sS "https://rest.uniprot.org/uniprotkb/P68871.fasta"

# NCBI E-utilities
curl -sS "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=nuccore&id=NM_000518.5&rettype=fasta&retmode=text"
```

UniProt data is distributed under CC BY 4.0; NCBI RefSeq data is public domain. Sequence IDs
and descriptions were kept; records were wrapped at 60 columns and the mRNA set was reduced to
the three records listed above. Verify checksums at run time: every uploaded or seeded file is
stored by SHA-256 and recorded in provenance.
