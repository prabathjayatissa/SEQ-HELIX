from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from seqal.bio.formats import (
    SequenceFormatError,
    classify_molecule,
    is_gzip,
    length_stats,
    parse_any,
    parse_fasta,
    parse_fastq,
    platform_guess,
)


def test_parse_fasta_basic(tmp_path: Path):
    p = tmp_path / "a.fa"
    p.write_text(">seq1 description\nACGT\nACGT\n\n>seq2\nTTTT\n")
    records = parse_fasta(p)
    assert [r.id for r in records] == ["seq1", "seq2"]
    assert records[0].seq == "ACGTACGT"


def test_parse_fasta_rejects_empty(tmp_path: Path):
    p = tmp_path / "empty.fa"
    p.write_text("")
    with pytest.raises(SequenceFormatError) as exc:
        parse_fasta(p)
    assert exc.value.code == "fasta.no_records"


def test_parse_fasta_rejects_duplicate_ids(tmp_path: Path):
    p = tmp_path / "dup.fa"
    p.write_text(">a\nACGT\n>a\nTTTT\n")
    with pytest.raises(SequenceFormatError) as exc:
        parse_fasta(p)
    assert exc.value.code == "fasta.duplicate_ids"


def test_parse_fastq(tmp_path: Path):
    p = tmp_path / "a.fq"
    p.write_text("@r1\nACGT\n+\nIIII\n@r2\nTTTT\n+\nJJJJ\n")
    records = parse_fastq(p)
    assert [r.seq for r in records] == ["ACGT", "TTTT"]


def test_fastq_rejects_malformed(tmp_path: Path):
    p = tmp_path / "bad.fq"
    p.write_text("@r1\nACGT\n+\n")
    with pytest.raises(SequenceFormatError) as exc:
        parse_fastq(p)
    assert exc.value.code == "fastq.truncated"


def test_detects_gzip(tmp_path: Path):
    raw = tmp_path / "a.fa"
    raw.write_text(">a\nACGTACGT\n>b\nACGTTCGT\n")
    gz = tmp_path / "a.fa.gz"
    with gzip.open(gz, "wb") as fh:
        fh.write(raw.read_bytes())
    assert is_gzip(gz)
    fmt, records = parse_any(gz)
    assert fmt == "fasta"
    assert len(records) == 2


@pytest.mark.parametrize(
    "seqs,expected",
    [
        (["ACGTACGT", "ACGTTCGT"], "dna"),
        (["ACGUACGU", "ACGUUCGU"], "rna"),
        (["MVHLTPEEK", "MVHLTDAEK"], "protein"),
        (["ACGTACGT", "ACGUACGU"], "mixed"),
    ],
)
def test_classify_molecule(seqs, expected):
    molecule, evidence = classify_molecule(seqs)
    assert molecule == expected
    assert evidence


def test_length_stats():
    class R:
        def __init__(self, seq):
            self.seq = seq

    stats = length_stats([R("ACGT"), R("ACGTACGT"), R("ACGTAC")])
    assert stats["count"] == 3
    assert stats["min"] == 4
    assert stats["max"] == 8
    assert stats["median"] == 6
    assert stats["total_bases"] == 18


def test_platform_guess():
    from seqal.bio.formats import SeqRecord

    platform, evidence = platform_guess(
        [SeqRecord("a", "", "ACGT" * 4), SeqRecord("b", "", "ACGT" * 4)], "fasta"
    )
    assert platform in {"sanger_or_amplicon", "unknown", "nanopore", "illumina"}
    assert evidence


def test_parse_any_unsupported(tmp_path: Path):
    p = tmp_path / "x.txt"
    p.write_text("not a sequence file at all")
    with pytest.raises(SequenceFormatError) as exc:
        parse_any(p)
    assert exc.value.code == "format.unsupported"
