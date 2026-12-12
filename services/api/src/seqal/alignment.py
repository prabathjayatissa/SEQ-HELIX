from __future__ import annotations

from pathlib import Path

from .bio.formats import SeqRecord, parse_fasta

_cache: dict[tuple[str, float, int], list[SeqRecord]] = {}


def load_alignment(path: str | Path) -> list[SeqRecord]:
    p = Path(path)
    st = p.stat()
    key = (str(p), st.st_mtime, st.st_size)
    records = _cache.get(key)
    if records is None:
        records = parse_fasta(p)
        if len(_cache) > 64:
            _cache.clear()
        _cache[key] = records
    return records


def window(
    records: list[SeqRecord],
    row_start: int,
    row_count: int,
    col_start: int,
    col_count: int,
) -> dict:
    n_rows = len(records)
    n_cols = len(records[0].seq) if records else 0
    rows = records[row_start:row_start + row_count]
    cols_end = min(col_start + col_count, n_cols)

    consensus: list[str] = []
    conservation: list[float] = []
    gaps: list[dict] = []
    from collections import Counter

    for c in range(col_start, cols_end):
        column = [r.seq[c] for r in records]
        non_gap = [x for x in column if x not in "-."]
        gap_fraction = 1 - (len(non_gap) / n_rows) if n_rows else 0
        gaps.append({"col": c, "fraction": round(gap_fraction, 4)})
        if not non_gap:
            consensus.append("-")
            conservation.append(0.0)
            continue
        base, count = Counter(non_gap).most_common(1)[0]
        freq = count / len(non_gap)
        conservation.append(round(freq, 4))
        consensus.append(base if freq >= 0.5 else "N")

    return {
        "n_rows": n_rows,
        "n_cols": n_cols,
        "row_start": row_start,
        "col_start": col_start,
        "col_end": cols_end,
        "rows": [{"id": r.id, "seq": r.seq[col_start:cols_end]} for r in rows],
        "consensus": "".join(consensus),
        "conservation": conservation,
        "gaps": gaps,
    }
