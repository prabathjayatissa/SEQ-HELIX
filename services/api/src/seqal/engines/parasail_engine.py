from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from ..bio.formats import SeqRecord
from .base import ArtifactDraft, EngineFailed, EngineSpec, RunContext

IUPAC: dict[str, frozenset[str]] = {
    "A": frozenset("A"),
    "C": frozenset("C"),
    "G": frozenset("G"),
    "T": frozenset("T"),
    "U": frozenset("U"),
    "R": frozenset("AG"),
    "Y": frozenset("CT"),
    "S": frozenset("CG"),
    "W": frozenset("AT"),
    "K": frozenset("GT"),
    "M": frozenset("AC"),
    "B": frozenset("CGT"),
    "D": frozenset("AGT"),
    "H": frozenset("ACT"),
    "V": frozenset("ACG"),
    "N": frozenset("ACGT"),
}
DNA_ALPHABET = "ACGTRYSWKMBDHVN"
RNA_ALPHABET = "ACGURYSWKMBDHVN"
PROTEIN_ALPHABET = "ACDEFGHIKLMNPQRSTVWYBXZ*"


class PairwiseParams(BaseModel):
    mode: Literal["global", "local", "semiglobal", "overlap"] = "global"
    matrix: Literal["auto", "nuc44", "blosum62", "pam250"] = "auto"
    match: int = Field(default=2, ge=0, le=100)
    mismatch: int = Field(default=-1, ge=-100, le=0)
    gap_open: int = Field(default=5, ge=0, le=1000, description="Gap opening penalty (positive)")
    gap_extend: int = Field(default=2, ge=0, le=1000, description="Gap extension penalty (positive)")
    alphabet: Literal["auto", "dna", "rna", "protein"] = "auto"


SPEC = EngineSpec(
    id="parasail",
    name="parasail (pairwise SIMD aligner)",
    version="1.3.4",
    capabilities=("pairwise",),
    molecules=("dna", "rna", "protein"),
    platforms=("any",),
    formats_in=("fasta", "fastq"),
    formats_out=("fasta", "json", "csv"),
    inputs_min=2,
    inputs_max=2,
    licence="BSD-3-Clause",
    commercial_ok=True,
    citation="Daily 2016, Parasail: SIMD C library for global, semi-global, and local pairwise sequence alignments. BMC Bioinformatics 17:81",
    citation_url="https://github.com/jeffdaily/parasail",
    executable=None,
    run_kind="inprocess",
    presets={
        "global-nt-default": {
            "description": "Global (Needleman-Wunsch), nucleotide, match 2 / mismatch -1, affine gaps 5/2",
            "params": {"mode": "global", "matrix": "auto", "gap_open": 5, "gap_extend": 2},
        },
        "local-nt-default": {
            "description": "Local (Smith-Waterman), nucleotide, match 2 / mismatch -1, affine gaps 5/2",
            "params": {"mode": "local", "matrix": "auto", "gap_open": 5, "gap_extend": 2},
        },
        "semi-global-nt": {
            "description": "Semi-global, free end gaps on both sequences",
            "params": {"mode": "semiglobal", "matrix": "auto", "gap_open": 5, "gap_extend": 2},
        },
        "protein-default": {
            "description": "Global, protein, BLOSUM62, gap penalties 11/1",
            "params": {"mode": "global", "matrix": "blosum62", "gap_open": 11, "gap_extend": 1},
        },
    },
    notes=(
        "Runs in-process through the official parasail Python bindings. E-values are not computed by "
        "parasail and are therefore reported as null, never estimated."
    ),
)


def _matrix(name: str, params: PairwiseParams):
    import parasail

    if name == "blosum62":
        return parasail.blosum62, PROTEIN_ALPHABET
    if name == "pam250":
        return parasail.pam250, PROTEIN_ALPHABET
    if name == "nuc44":
        return parasail.nuc44, "ACGTUNRYSWKMBDHV"

    alphabet = RNA_ALPHABET if params.alphabet == "rna" else DNA_ALPHABET
    m = parasail.matrix_create(alphabet, params.match, params.mismatch)
    idx = {c: int(m.mapper[ord(c)]) for c in alphabet}
    for a in alphabet:
        for b in alphabet:
            score = params.match if IUPAC[a] & IUPAC[b] else params.mismatch
            m.set_value(idx[a], idx[b], score)
    return m, alphabet


def _cigar_ops(cigar: str) -> list[tuple[int, str]]:
    return [(int(n), op) for n, op in re.findall(r"(\d+)([=MXID])", cigar)]


def _rebuild(cigar: str, query: str, ref: str, q_start: int, r_start: int):
    q_parts: list[str] = []
    r_parts: list[str] = []
    qi, ri = q_start, r_start
    for n, op in _cigar_ops(cigar):
        if op in ("=", "M"):
            q_parts.append(query[qi:qi + n])
            r_parts.append(ref[ri:ri + n])
            qi += n
            ri += n
        elif op == "X":
            q_parts.append(query[qi:qi + n])
            r_parts.append(ref[ri:ri + n])
            qi += n
            ri += n
        elif op == "I":
            q_parts.append(query[qi:qi + n])
            r_parts.append("-" * n)
            qi += n
        elif op == "D":
            q_parts.append("-" * n)
            r_parts.append(ref[ri:ri + n])
            ri += n
    return "".join(q_parts), "".join(r_parts), qi, ri


def _metrics(q_aln: str, r_aln: str, matrix, alphabet: str, score: int) -> dict:
    idx = {c: int(matrix.mapper[ord(c)]) for c in alphabet}
    matches = mismatches = gap_cols = 0
    positive = 0
    for a, b in zip(q_aln, r_aln):
        if a == "-" or b == "-":
            gap_cols += 1
            continue
        if a == b:
            matches += 1
        else:
            mismatches += 1
        if a in idx and b in idx:
            if matrix.matrix[idx[a]][idx[b]] > 0:
                positive += 1
    aligned = max(len(q_aln), 1)
    non_gap = max(aligned - gap_cols, 1)
    return {
        "score": score,
        "evalue": None,
        "evalue_note": "parasail does not compute E-values; null is reported rather than estimated",
        "aligned_columns": aligned,
        "matches": matches,
        "mismatches": mismatches,
        "gap_columns": gap_cols,
        "identity": round(matches / aligned, 6),
        "identity_excluding_gaps": round(matches / non_gap, 6),
        "similarity": round((matches + positive - matches) / non_gap, 6) if non_gap else 0.0,
        "gap_fraction": round(gap_cols / aligned, 6),
    }


class ParasailEngine:
    spec = SPEC
    params_schema = PairwiseParams.model_json_schema()

    def available(self) -> tuple[bool, str]:
        try:
            import parasail  # noqa: F401
        except Exception as exc:  # pragma: no cover
            return False, f"parasail Python bindings not importable: {exc}"
        return True, ""

    def resolved_version(self) -> str:
        import parasail

        return str(getattr(parasail, "__version__", "unknown"))

    def validate(self, params: dict) -> dict:
        try:
            return PairwiseParams(**params).model_dump()
        except ValidationError as exc:
            raise ValueError(f"Invalid pairwise parameters: {exc.errors()}") from exc

    def run(self, ctx: RunContext) -> list[ArtifactDraft]:
        import parasail

        params = PairwiseParams(**ctx.params)
        records: list[SeqRecord] = [r for inp in ctx.inputs for r in inp.records]
        if len(records) != 2:
            raise EngineFailed(
                "Pairwise alignment needs exactly two sequences, "
                f"but {len(records)} were provided.",
                hint="Select two sequences, or use a multiple sequence alignment engine.",
            )

        molecule = params.alphabet
        if molecule == "auto":
            from ..bio.formats import classify_molecule

            molecule, _ = classify_molecule([r.seq for r in records])
        if molecule == "mixed" or molecule == "unknown":
            raise EngineFailed(
                "Could not determine whether the input is nucleotide or protein.",
                hint="Set the alphabet explicitly (dna, rna or protein).",
            )

        if params.matrix == "auto":
            matrix_name = "blosum62" if molecule == "protein" else ("nuc44" if any(
                c in "NRYSWKMBDHV" for r in records for c in r.seq.upper()
            ) else "nuc-custom")
        else:
            matrix_name = params.matrix

        if matrix_name in ("blosum62", "pam250") and molecule != "protein":
            raise EngineFailed(
                f"Matrix {matrix_name} is a protein matrix but the input was detected as {molecule}.",
                hint="Use a nucleotide matrix (auto/nuc44) or set the alphabet to protein.",
            )
        if matrix_name in ("nuc44", "nuc-custom") and molecule == "protein":
            raise EngineFailed(
                "A nucleotide matrix was requested for a protein alignment.",
                hint="Use blosum62 or pam250.",
            )

        if matrix_name == "nuc-custom":
            matrix, alphabet = _matrix("custom", params)
        else:
            matrix, alphabet = _matrix(matrix_name, params)

        allowed = set(alphabet)
        for r in records:
            bad = sorted({c for c in r.seq.upper() if c not in allowed})
            if bad:
                raise EngineFailed(
                    f"Character(s) {''.join(bad)[:10]} are not supported by the {matrix_name} matrix.",
                    hint="Remove or replace unsupported residues, or choose a different matrix.",
                )

        ctx.emit("progress", {"stage": "align", "pct": 20, "message": f"parasail {params.mode} alignment"})

        q, t = records[0].seq.upper(), records[1].seq.upper()
        fn_map = {
            "global": parasail.nw_trace,
            "local": parasail.sw_trace,
            "semiglobal": parasail.sg_trace,
            "overlap": parasail.sg_trace,
        }
        try:
            result = fn_map[params.mode](q, t, params.gap_open, params.gap_extend, matrix)
        except Exception as exc:  # parasail raises on pathological matrices
            raise EngineFailed(f"parasail failed: {exc}", hint="Check scoring parameters.") from exc

        cigar = result.cigar.decode.decode() if isinstance(result.cigar.decode, bytes) else str(result.cigar.decode)
        consumed_q = sum(n for n, op in _cigar_ops(cigar) if op in ("=", "X", "M", "I"))
        consumed_t = sum(n for n, op in _cigar_ops(cigar) if op in ("=", "X", "M", "D"))
        q_start = max(result.end_query - consumed_q + 1, 0) if params.mode == "local" else 0
        t_start = max(result.end_ref - consumed_t + 1, 0) if params.mode == "local" else 0
        q_aln, t_aln, q_end, t_end = _rebuild(cigar, q, t, q_start, t_start)

        metrics = _metrics(q_aln, t_aln, matrix, alphabet, int(result.score))
        metrics.update(
            {
                "engine": "parasail",
                "engine_version": self.resolved_version(),
                "mode": params.mode,
                "engine_function": f"parasail.{fn_map[params.mode].__name__}",
                "matrix": matrix_name if matrix_name != "nuc-custom" else f"nuc-custom(match={params.match},mismatch={params.mismatch})",
                "gap_open": params.gap_open,
                "gap_extend": params.gap_extend,
                "molecule": molecule,
                "query_id": records[0].id,
                "target_id": records[1].id,
                "query_length": len(q),
                "target_length": len(t),
                "query_aligned": [q_start, q_end],
                "target_aligned": [t_start, t_end],
                "cigar": cigar,
                "coordinate_system": "0-based, half-open",
                "identity_definition": "identical columns / aligned columns (gaps included)",
                "iupac_policy": (
                    "Ambiguous codes score as a match when their nucleotide sets intersect, "
                    "otherwise as the configured mismatch. Recorded per run."
                )
                if matrix_name == "nuc-custom"
                else "matrix-defined",
            }
        )
        if params.mode == "overlap":
            metrics["mode_note"] = (
                "parasail 1.3.4 exposes no dedicated overlap kernel; overlap is reported using the "
                "semi-global kernel (free end gaps on both sequences). The effective engine function "
                "is recorded above."
            )

        ctx.emit("progress", {"stage": "parse", "pct": 80, "message": "writing alignment and metrics"})

        outdir = ctx.workdir / "out"
        outdir.mkdir(parents=True, exist_ok=True)

        aln_path = outdir / "alignment.aln.fasta"
        with open(aln_path, "w", encoding="utf-8") as fh:
            for rec, aln in ((records[0], q_aln), (records[1], t_aln)):
                fh.write(f">{rec.id} aligned={len(aln)} original={len(rec.seq)}\n")
                for i in range(0, len(aln), 60):
                    fh.write(aln[i:i + 60] + "\n")

        metrics_path = outdir / "metrics.json"
        metrics_path.write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")

        csv_path = outdir / "summary.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["metric", "value"])
            for k in ("engine", "engine_version", "mode", "matrix", "score", "identity",
                      "identity_excluding_gaps", "similarity", "matches", "mismatches",
                      "gap_columns", "aligned_columns", "query_length", "target_length"):
                w.writerow([k, metrics.get(k)])

        ctx.meta.update(
            {
                "engine_function": metrics["engine_function"],
                "score": metrics["score"],
                "cigar": cigar,
                "mode": params.mode,
            }
        )
        ctx.emit("progress", {"stage": "done", "pct": 100, "message": "parasail finished"})
        return [
            ArtifactDraft("alignment", "fasta", "alignment.aln.fasta", aln_path,
                          meta={"n_rows": 2, "n_cols": len(q_aln), "molecule": molecule,
                                "mode": params.mode}),
            ArtifactDraft("metrics", "json", "metrics.json", metrics_path, meta={"identity": metrics["identity"], "score": metrics["score"]}),
            ArtifactDraft("table", "csv", "summary.csv", csv_path),
        ]
