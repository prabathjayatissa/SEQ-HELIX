from __future__ import annotations

import tempfile
from pathlib import Path

from .advisor import detect_payload
from .formats import (
    classify_molecule,
    is_gzip,
    length_stats,
    parse_any,
    platform_guess,
)


def detect_file(path: Path) -> tuple[dict, object]:
    fmt, records = parse_any(path)
    molecule, evidence = classify_molecule([r.seq for r in records])
    platform, platform_evidence = platform_guess(records, fmt)
    payload = detect_payload(
        fmt=fmt,
        compression="gzip" if is_gzip(path) else "none",
        molecule=molecule,
        records=records,
        evidence=evidence,
        platform=platform,
        platform_evidence=platform_evidence,
    )
    payload["lengths"] = length_stats(records)
    return payload, records


def detect_text(text: str, tmpdir: Path) -> tuple[dict, object]:
    if not text.strip():
        raise ValueError("No sequence text was provided.")
    tmpdir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".fa", dir=tmpdir, delete=False, encoding="utf-8") as fh:
        fh.write(text)
        tmp_path = Path(fh.name)
    try:
        return detect_file(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)
