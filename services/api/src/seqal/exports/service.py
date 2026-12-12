from __future__ import annotations

from pathlib import Path

from ..alignment import load_alignment
from ..errors import Problem
from . import render


def export(artifact_id: str, artifact_path: str, fmt: str) -> tuple[bytes, str, str]:
    if fmt not in render.MIME:
        raise Problem(
            422,
            "export.unsupported",
            "Unsupported export format",
            f"'{fmt}' is not supported in Phase 1.",
            "Use one of: " + ", ".join(sorted(render.MIME)),
        )
    records = load_alignment(Path(artifact_path))
    payload = render.render(records, fmt)
    name = f"{artifact_id[:8]}-alignment.{render.EXT[fmt]}"
    return payload, name, render.MIME[fmt]
