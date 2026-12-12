from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from ..bio.formats import SeqRecord
from .base import ArtifactDraft, RunContext


def summarise(records: list[SeqRecord], molecule: str) -> dict:
    if not records:
        raise ValueError("empty alignment")
    n_rows = len(records)
    n_cols = len(records[0].seq)
    if any(len(r.seq) != n_cols for r in records):
        raise ValueError("alignment rows have unequal lengths")

    gap_chars = {"-", "."}
    consensus: list[str] = []
    conservation: list[float] = []
    gap_fraction: list[float] = []
    consensus_freq: list[float] = []

    for col in range(n_cols):
        column = [r.seq[col].upper() for r in records]
        non_gap = [c for c in column if c not in gap_chars]
        gap_fraction.append(round(1 - len(non_gap) / n_rows, 4))
        if not non_gap:
            consensus.append("-")
            conservation.append(0.0)
            consensus_freq.append(0.0)
            continue
        counts = Counter(non_gap)
        base, count = counts.most_common(1)[0]
        freq = count / len(non_gap)
        conservation.append(round(freq, 4))
        consensus_freq.append(round(freq, 4))
        consensus.append(base if freq >= 0.5 else ("N" if molecule != "protein" else "X"))

    consensus_str = "".join(consensus)
    variable_sites = sum(1 for c in conservation if c < 0.999)
    return {
        "n_rows": n_rows,
        "n_cols": n_cols,
        "sequence_ids": [r.id for r in records],
        "molecule": molecule,
        "consensus": consensus_str,
        "conservation": conservation,
        "gap_fraction": gap_fraction,
        "consensus_frequency": consensus_freq,
        "variable_sites": variable_sites,
        "gap_fraction_overall": round(sum(gap_fraction) / n_cols, 4),
        "identities": [round(_identity_to_consensus(r.seq, consensus_str), 4) for r in records],
        "conservation_definition": "majority non-gap base frequency per column (gaps ignored)",
    }


def _identity_to_consensus(seq: str, consensus: str) -> float:
    comparable = [(a, b) for a, b in zip(seq, consensus) if a != "-" and b != "-"]
    if not comparable:
        return 0.0
    return sum(1 for a, b in comparable if a.upper() == b.upper()) / len(comparable)


def write_artifacts(
    ctx: RunContext,
    alignment_path: Path,
    records: list[SeqRecord],
    molecule: str,
    summary: dict,
    engine_meta: dict,
    stderr_log: str,
) -> list[ArtifactDraft]:
    outdir = ctx.workdir / "out"
    outdir.mkdir(parents=True, exist_ok=True)

    summary_path = outdir / "msa.summary.json"
    payload = {"engine": engine_meta, "params": ctx.params, **summary}
    summary_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    consensus_path = outdir / "consensus.fasta"
    consensus_path.write_text(f">consensus\n{summary['consensus']}\n", encoding="utf-8")

    table_path = outdir / "per_sequence.csv"
    with open(table_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["sequence_id", "length", "gaps", "identity_to_consensus"])
        for rec, identity in zip(records, summary["identities"]):
            w.writerow([rec.id, len(rec.seq), rec.seq.count("-") + rec.seq.count("."), identity])

    log_path = outdir / "engine.log"
    log_path.write_text(stderr_log[-200_000:], encoding="utf-8")

    return [
        ArtifactDraft("alignment", "fasta", "alignment.aln.fasta", alignment_path,
                      meta={"n_rows": summary["n_rows"], "n_cols": summary["n_cols"],
                            "molecule": molecule}),
        ArtifactDraft("summary", "json", "msa.summary.json", summary_path),
        ArtifactDraft("consensus", "fasta", "consensus.fasta", consensus_path),
        ArtifactDraft("table", "csv", "per_sequence.csv", table_path),
        ArtifactDraft("log", "text", "engine.log", log_path),
    ]
