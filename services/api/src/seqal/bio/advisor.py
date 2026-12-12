from __future__ import annotations

from .formats import length_stats


def recommend(molecule: str, n_records: int, lengths: dict, platform: str, has_ambiguity: bool = False) -> dict:
    warnings: list[str] = []
    unit = "aa" if molecule == "protein" else "bp"
    if molecule == "mixed":
        warnings.append("The input mixes nucleotide and protein alphabets; choose an engine and alphabet explicitly.")
    if has_ambiguity:
        warnings.append("IUPAC ambiguity codes are present; the IUPAC scoring policy is recorded in provenance.")

    if n_records == 2:
        mean = lengths.get("mean", 0)
        ratio = (lengths.get("max", 1) / max(lengths.get("min", 1), 1))
        protein = molecule == "protein"
        if protein:
            preset = "protein-default"
            why = (
                "Two protein sequences were detected. A global alignment with BLOSUM62 and 11/1 affine "
                "gap penalties is the standard way to compare homologs end to end."
            )
        elif ratio > 2.5:
            preset = "local-nt-default"
            why = (
                f"The two sequences differ in length by {ratio:.1f}x (min {lengths['min']} {unit}, max {lengths['max']} {unit}). "
                "Local alignment (Smith-Waterman) finds the shared region instead of forcing end-to-end gaps."
            )
        else:
            preset = "global-nt-default"
            why = (
                f"Two {('protein' if protein else 'nucleotide')} sequences of comparable length "
                f"({lengths['min']}-{lengths['max']} {unit}) were detected. "
                "Global Needleman-Wunsch with affine gaps compares them end to end with an explicit score."
            )
        if mean > 50_000:
            warnings.append("Inputs above ~50 kb make traceback memory-heavy; consider local alignment or a mapper.")
        return {
            "engine": "parasail",
            "preset": preset,
            "why": why,
            "warnings": warnings,
            "alternatives": [
                {
                    "engine": "mafft",
                    "preset": "auto",
                    "why": "MAFFT can also align two sequences; useful as a second opinion on gap placement.",
                }
            ],
        }

    if n_records >= 3:
        why = (
            f"{n_records} sequences (max length {lengths['max']} {unit}) were detected, which is a multiple sequence "
            "alignment problem. MAFFT --auto selects FFT-NS-2, L-INS-i or G-INS-i from the input size and is the "
            "best default across nucleotide and protein data."
        )
        if n_records > 200:
            warnings.append("Above ~200 sequences MAFFT switches to fast heuristics; accuracy may drop.")
        if lengths.get("max", 0) > 20_000:
            warnings.append("Very long sequences: MSA memory grows with rows x columns; consider windowing.")
        return {
            "engine": "mafft",
            "preset": "auto",
            "why": why,
            "warnings": warnings,
            "alternatives": [
                {
                    "engine": "muscle",
                    "preset": "default",
                    "why": "MUSCLE v5 is fast and often differs on gap placement; use it to check robustness.",
                }
            ],
        }

    return {
        "engine": None,
        "preset": None,
        "why": "At least two sequences are needed for an alignment.",
        "warnings": ["Only one sequence was provided."],
        "alternatives": [],
    }


def detect_payload(
    fmt: str,
    compression: str,
    molecule: str,
    records,
    evidence: list[str],
    platform: str,
    platform_evidence: list[str],
) -> dict:
    lengths = length_stats(records)
    has_ambiguity = any(c in "RYSWKMBDHVN" for r in records for c in r.seq.upper())
    recommendation = recommend(molecule, len(records), lengths, platform, has_ambiguity)
    return {
        "format": fmt,
        "compression": compression,
        "molecule": molecule,
        "n_records": len(records),
        "lengths": lengths,
        "platform_guess": platform,
        "evidence": evidence + platform_evidence,
        "has_ambiguity": has_ambiguity,
        "recommendation": recommendation,
        "ruo": True,
    }
