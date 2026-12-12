from __future__ import annotations

from pathlib import Path

import pytest

from seqal.bio.formats import SeqRecord
from seqal.exports.render import render, validate_alignment
from seqal.errors import Problem

RECORDS = [
    SeqRecord("seq_a", "", "ACGT--ACGTACGT"),
    SeqRecord("seq_b", "", "ACGTGGACGTACGT"),
    SeqRecord("seq_c", "", "AC-T--ACGTACGT"),
]


@pytest.mark.parametrize("fmt", ["fasta", "clustal", "stockholm", "phylip", "csv", "svg", "png", "pdf"])
def test_render_all_formats(fmt: str):
    payload = render(RECORDS, fmt)
    assert payload
    if fmt in {"fasta", "clustal", "stockholm", "phylip", "csv"}:
        text = payload.decode()
        assert "seq_a" in text
    if fmt == "png":
        assert payload[:8] == b"\x89PNG\r\n\x1a\n"
    if fmt == "pdf":
        assert payload[:4] == b"%PDF"


def test_fasta_roundtrip(tmp_path: Path):
    payload = render(RECORDS, "fasta")
    assert payload.decode().count(">") == 3


def test_clustal_header():
    text = render(RECORDS, "clustal").decode()
    assert text.startswith("CLUSTAL W multiple sequence alignment")


def test_stockholm_terminator():
    text = render(RECORDS, "stockholm").decode()
    assert text.startswith("# STOCKHOLM 1.0")
    assert text.strip().endswith("//")


def test_phylip_shape():
    text = render(RECORDS, "phylip").decode()
    first = text.splitlines()[0]
    assert first == "3 14"


def test_phylip_deduplicates_truncated_names():
    records = [SeqRecord("ABCDEFGHIJK1", "", "ACGT"), SeqRecord("ABCDEFGHIJK2", "", "ACGT")]
    text = render(records, "phylip").decode()
    names = [line.split()[0] for line in text.splitlines()[1:]]
    assert len(set(names)) == 2


def test_svg_escapes_ids():
    records = [SeqRecord("a<b>&c", "", "ACGT"), SeqRecord("b", "", "ACGT")]
    text = render(records, "svg").decode()
    assert "&lt;" in text
    assert "&amp;" in text


def test_ragged_alignment_rejected():
    bad = [SeqRecord("a", "", "ACGT"), SeqRecord("b", "", "ACG")]
    with pytest.raises(Problem) as exc:
        validate_alignment(bad)
    assert exc.value.code == "export.ragged"


def test_single_row_rejected():
    with pytest.raises(Problem):
        validate_alignment([SeqRecord("a", "", "ACGT")])


def test_unsupported_format():
    with pytest.raises(Problem) as exc:
        render(RECORDS, "xlsx")
    assert exc.value.code == "export.unsupported"
