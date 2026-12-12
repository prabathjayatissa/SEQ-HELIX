from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from seqal.bio.formats import SeqRecord, parse_fasta
from seqal.config import get_settings, tool_env
from seqal.engines.base import EngineFailed, InputData, RunContext
from seqal.engines.registry import catalog, get_engine


def ctx(tmp_path: Path, engine_params: dict, records: list[SeqRecord]) -> RunContext:
    return RunContext(
        run_id="test",
        workdir=tmp_path / "work",
        params=engine_params,
        inputs=[InputData("query", Path("input.fa"), records)],
        emit=lambda kind, payload: None,
        env=tool_env(get_settings()),
    )


def aligned_map(path: Path) -> dict[str, str]:
    return {r.id: r.seq for r in parse_fasta(path)}


# --------------------------------------------------------------------- registry

def test_catalog_reports_three_engines():
    items = {e["id"]: e for e in catalog()}
    assert {"parasail", "mafft", "muscle"} <= set(items)
    assert items["parasail"]["licence"]["spdx"] == "BSD-3-Clause"
    for engine in items.values():
        assert "params_schema" in engine
        assert "citation" in engine


# --------------------------------------------------------------------- pairwise

def test_parasail_matches_direct_api(tmp_path: Path):
    import parasail

    engine = get_engine("parasail")
    q, t = "ACGTTGCAACGTACGT", "ACGTTGCAAGTACGT"
    records = [SeqRecord("q", "", q), SeqRecord("t", "", t)]
    params = engine.validate(
        {"mode": "global", "matrix": "nuc44", "gap_open": 5, "gap_extend": 2}
    )
    drafts = engine.run(ctx(tmp_path, params, records))

    metrics = json.loads((tmp_path / "work" / "out" / "metrics.json").read_text())
    expected = parasail.nw_trace(q, t, 5, 2, parasail.nuc44).score
    assert metrics["score"] == expected
    assert metrics["evalue"] is None
    assert metrics["engine_function"] == "parasail.nw_trace"
    assert metrics["identity_definition"]

    alignment = tmp_path / "work" / "out" / "alignment.aln.fasta"
    rows = parse_fasta(alignment)
    assert len(rows) == 2
    assert len(rows[0].seq) == len(rows[1].seq) == metrics["aligned_columns"]
    assert "".join(r.seq for r in rows).replace("-", "") == q + t
    assert {d.role for d in drafts} == {"alignment", "metrics", "table"}


def test_parasail_local_mode_changes_kernel(tmp_path: Path):
    engine = get_engine("parasail")
    records = [SeqRecord("q", "", "TTTTACGTACGTAAAA"), SeqRecord("t", "", "ACGTACGT")]
    params = engine.validate({"mode": "local", "matrix": "nuc44"})
    engine.run(ctx(tmp_path, params, records))
    metrics = json.loads((tmp_path / "work" / "out" / "metrics.json").read_text())
    assert metrics["engine_function"] == "parasail.sw_trace"
    assert metrics["mode"] == "local"


def test_parasail_rejects_wrong_arity(tmp_path: Path):
    engine = get_engine("parasail")
    records = [SeqRecord(str(i), "", "ACGT") for i in range(3)]
    with pytest.raises(EngineFailed):
        engine.run(ctx(tmp_path, engine.validate({}), records))


def test_parasail_protein_matrix_guard(tmp_path: Path):
    engine = get_engine("parasail")
    records = [SeqRecord("a", "", "MVHLTPEEK"), SeqRecord("b", "", "MVHLTDAEK")]
    with pytest.raises(EngineFailed) as exc:
        engine.run(ctx(tmp_path, engine.validate({"matrix": "nuc44"}), records))
    assert "nucleotide" in str(exc.value).lower()


def test_parasail_iupac_is_deterministic(tmp_path: Path):
    engine = get_engine("parasail")
    records = [SeqRecord("a", "", "ACGTNACGT"), SeqRecord("b", "", "ACGTGACGT")]
    params = engine.validate({"mode": "global", "matrix": "auto"})
    engine.run(ctx(tmp_path, params, records))
    metrics = json.loads((tmp_path / "work" / "out" / "metrics.json").read_text())
    assert metrics["matrix"].startswith("nuc44")
    assert metrics["iupac_policy"]


# --------------------------------------------------------------------- MSA

def test_mafft_matches_cli(tmp_path: Path):
    engine = get_engine("mafft")
    available, _ = engine.available()
    if not available:
        pytest.skip("MAFFT is not installed")

    records = [
        SeqRecord("a", "", "MVHLTPEEKSAVTALWGKVNVDEVGGEALGRLLVVYPWTQRFFES"),
        SeqRecord("b", "", "MVHLTDAEKAAVSCLWGKVNSDEVGGEALGRLLVVYPWTQRFFES"),
        SeqRecord("c", "", "MVLSPADKTNVKAAWGKVGAHAGEYGAEALERMFLSFPTTKTYFPHF"),
    ]
    params = engine.validate({"strategy": "auto", "threads": 1})
    drafts = engine.run(ctx(tmp_path, params, records))
    ours = aligned_map(tmp_path / "work" / "out" / "alignment.aln.fasta")

    staged = tmp_path / "work" / "input.fa"
    proc = subprocess.run(
        ["mafft", "--auto", str(staged)],
        capture_output=True,
        text=True,
        env=tool_env(get_settings()),
        check=True,
    )
    (tmp_path / "cli.fa").write_text(proc.stdout)
    theirs = aligned_map(tmp_path / "cli.fa")
    assert ours == theirs
    assert {d.role for d in drafts} >= {"alignment", "summary", "consensus", "log"}


def test_mafft_requires_three_sequences(tmp_path: Path):
    engine = get_engine("mafft")
    records = [SeqRecord("a", "", "ACGT"), SeqRecord("b", "", "ACGT")]
    with pytest.raises(EngineFailed):
        engine.run(ctx(tmp_path, engine.validate({"strategy": "auto"}), records))


def test_muscle_aligns(tmp_path: Path):
    engine = get_engine("muscle")
    available, _ = engine.available()
    if not available:
        pytest.skip("MUSCLE v5 is not installed")
    records = [
        SeqRecord("a", "", "MVHLTPEEKSAVTALWGKVNVDEVGGEALGRLLVVYPWTQRFFES"),
        SeqRecord("b", "", "MVHLTDAEKAAVSCLWGKVNSDEVGGEALGRLLVVYPWTQRFFES"),
        SeqRecord("c", "", "MVLSPADKTNVKAAWGKVGAHAGEYGAEALERMFLSFPTTKTYFPHF"),
    ]
    engine.run(ctx(tmp_path, engine.validate({"threads": 1}), records))
    rows = parse_fasta(tmp_path / "work" / "out" / "alignment.aln.fasta")
    assert len({len(r.seq) for r in rows}) == 1
