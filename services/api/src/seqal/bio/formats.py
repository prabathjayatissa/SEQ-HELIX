from __future__ import annotations

import gzip
import re
from dataclasses import dataclass
from pathlib import Path

DNA = set("ACGTRYSWKMBDHVN")
RNA = set("ACGURYSWKMBDHVN")
AA = set("ACDEFGHIKLMNPQRSTVWYBXZJUO*")

# Characters that are unambiguously amino-acid-only.
AA_ONLY = set("EFILPQZJO*")


class SequenceFormatError(ValueError):
    def __init__(self, code: str, message: str, hint: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint


@dataclass(frozen=True)
class SeqRecord:
    id: str
    description: str
    seq: str

    @property
    def length(self) -> int:
        return len(self.seq)


def is_gzip(path: Path) -> bool:
    with open(path, "rb") as fh:
        return fh.read(2) == b"\x1f\x8b"


def open_text(path: Path):
    if is_gzip(path):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, "rt", encoding="utf-8", errors="replace")


def sniff_format(path: Path) -> str:
    with open_text(path) as fh:
        first = ""
        for line in fh:
            if line.strip():
                first = line
                break
        if not first:
            return "unknown"
        if first.startswith(">"):
            return "fasta"
        if first.startswith("@"):
            header = first
            # Look for the '+' separator within a reasonable distance.
            for _ in range(3):
                seq = fh.readline()
                plus = fh.readline()
                if not plus:
                    break
                if plus.startswith("+"):
                    return "fastq"
                if header and seq and not plus.startswith("+"):
                    break
        return "unknown"


def parse_fasta(path: Path) -> list[SeqRecord]:
    records: list[SeqRecord] = []
    cur_id: str | None = None
    cur_desc = ""
    chunks: list[str] = []

    def flush() -> None:
        nonlocal cur_id, cur_desc, chunks
        if cur_id is not None:
            seq = "".join(chunks).replace(" ", "").replace("\t", "")
            records.append(SeqRecord(cur_id, cur_desc, seq))
        cur_id, cur_desc, chunks = None, "", []

    with open_text(path) as fh:
        for line in fh:
            line = line.rstrip("\n\r")
            if not line:
                continue
            if line.startswith(">"):
                flush()
                header = line[1:].strip()
                if not header:
                    raise SequenceFormatError("fasta.empty_header", "FASTA header is empty", "Give every record a non-empty ID.")
                parts = header.split(None, 1)
                cur_id = parts[0]
                cur_desc = parts[1] if len(parts) > 1 else ""
            else:
                if cur_id is None:
                    raise SequenceFormatError(
                        "fasta.no_header",
                        "Sequence data appears before the first FASTA header.",
                        "Start the file with a '>' header line.",
                    )
                chunks.append(line.strip())
    flush()

    if not records:
        raise SequenceFormatError("fasta.no_records", "No sequences found.", "Provide at least one FASTA record.")
    seen: set[str] = set()
    for r in records:
        if not r.seq:
            raise SequenceFormatError("fasta.empty_record", f"Record '{r.id}' has no sequence.", "Remove the empty record.")
        if r.id in seen:
            raise SequenceFormatError(
                "fasta.duplicate_ids",
                f"Duplicate sequence ID '{r.id}'.",
                "Make record IDs unique; duplicate IDs make alignments ambiguous.",
            )
        seen.add(r.id)
    return records


def parse_fastq(path: Path) -> list[SeqRecord]:
    records: list[SeqRecord] = []
    with open_text(path) as fh:
        lines = [ln.rstrip("\n\r") for ln in fh]
    i = 0
    while i < len(lines):
        if not lines[i]:
            i += 1
            continue
        if not lines[i].startswith("@"):
            raise SequenceFormatError(
                "fastq.bad_header", f"Expected '@' header at line {i + 1}.", "Check the FASTQ record structure."
            )
        if i + 3 >= len(lines):
            raise SequenceFormatError("fastq.truncated", "FASTQ file ends mid-record.", "Re-export the FASTQ file.")
        header = lines[i][1:]
        seq = lines[i + 1]
        plus = lines[i + 2]
        qual = lines[i + 3]
        if not plus.startswith("+"):
            raise SequenceFormatError("fastq.missing_plus", f"Missing '+' line at {i + 3}.", "Check the FASTQ structure.")
        if len(seq) != len(qual):
            raise SequenceFormatError(
                "fastq.quality_length",
                f"Sequence and quality lengths differ in record '{header.split()[0]}'.",
                "The file is corrupt or not FASTQ.",
            )
        rec_id = header.split()[0]
        desc = header[len(rec_id):].strip()
        records.append(SeqRecord(rec_id, desc, seq))
        i += 4
    if not records:
        raise SequenceFormatError("fastq.no_records", "No FASTQ records found.", "Provide at least one record.")
    return records


def parse_any(path: Path) -> tuple[str, list[SeqRecord]]:
    fmt = sniff_format(path)
    if fmt == "fasta":
        return fmt, parse_fasta(path)
    if fmt == "fastq":
        return fmt, parse_fastq(path)
    raise SequenceFormatError(
        "format.unsupported",
        "Could not recognise this file as FASTA or FASTQ.",
        "Phase 1 accepts FASTA and FASTQ, optionally gzip-compressed.",
    )


def classify_molecule(sequences: list[str]) -> tuple[str, list[str]]:
    """Return (molecule, evidence). Deterministic and conservative."""
    evidence: list[str] = []
    if not sequences:
        return "unknown", ["no sequences"]

    joined = "".join(s.upper() for s in sequences)
    chars = set(joined)
    invalid = chars - (DNA | RNA | AA)
    if invalid:
        evidence.append(f"non-biological characters present: {''.join(sorted(invalid))[:10]}")
        return "mixed", evidence

    has_u = "U" in chars
    has_t = "T" in chars
    aa_only = chars & AA_ONLY

    if has_u and has_t:
        evidence.append("both T and U present")
        return "mixed", evidence
    if has_u:
        evidence.append("contains U and no T")
        return "rna", evidence
    if aa_only:
        evidence.append(f"contains amino-acid-specific residues ({''.join(sorted(aa_only))})")
        return "protein", evidence
    if "N" in chars and not has_t:
        evidence.append("IUPAC nucleotide ambiguity codes present")
    evidence.append("alphabet is a subset of A/C/G/T (and IUPAC ambiguity codes)")
    return "dna", evidence


def validate_alphabet(records: list[SeqRecord], molecule: str) -> None:
    allowed = {"dna": DNA, "rna": RNA, "protein": AA}.get(molecule)
    if allowed is None:
        return
    offending = sorted({c for r in records for c in r.seq.upper() if c not in allowed})
    if offending:
        raise SequenceFormatError(
            "alphabet.invalid",
            f"Characters not valid for {molecule}: {''.join(offending)[:12]}",
            "Check that the detected molecule type matches the data.",
        )


def length_stats(records: list[SeqRecord]) -> dict:
    lengths = sorted(len(r.seq) for r in records)
    n = len(lengths)
    total = sum(lengths)
    return {
        "count": n,
        "total_bases": total,
        "min": lengths[0],
        "max": lengths[-1],
        "mean": round(total / n, 1),
        "median": lengths[n // 2],
        "n50": _n50(lengths, total),
    }


def _n50(lengths: list[int], total: int) -> int:
    acc = 0
    for length in reversed(lengths):
        acc += length
        if acc >= total / 2:
            return length
    return 0


_LONG_READ = re.compile(r"(ont|nanopore|pacbio|hifi|movie|zmw|read_?len)", re.IGNORECASE)


def platform_guess(records: list[SeqRecord], fmt: str) -> tuple[str, list[str]]:
    """Conservative platform fingerprinting; returns (platform, evidence)."""
    evidence: list[str] = []
    if fmt not in {"fasta", "fastq"}:
        return "unknown", evidence
    n = len(records)
    mean = sum(len(r.seq) for r in records) / max(n, 1)
    maxlen = max(len(r.seq) for r in records)
    headers = " ".join(r.id + " " + r.description for r in records[:50])

    if n == 1:
        evidence.append("single record: platform not inferable")
        return "unknown", evidence

    if _LONG_READ.search(headers):
        if re.search(r"(hifi|ccs|movie)", headers, re.IGNORECASE):
            evidence.append("long-read header markers (hifi/ccs/movie)")
            return "pacbio_hifi", evidence
        evidence.append("long-read header markers (ont/nanopore)")
        return "ont", evidence

    if mean >= 1000 or maxlen >= 2000:
        evidence.append(f"mean read length {mean:.0f} bp with max {maxlen} bp is long-read-like")
        return "long_read", evidence

    if 100 <= mean <= 320 and n >= 20:
        evidence.append(f"{n} reads of ~{mean:.0f} bp is short-read-like")
        return "short_read", evidence

    if n < 20 and mean <= 1000:
        evidence.append("few reads and short length: Sanger/amplicon-like")
        return "sanger_or_amplicon", evidence

    evidence.append("no strong platform signature")
    return "unknown", evidence
