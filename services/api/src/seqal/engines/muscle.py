from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field

from .base import EngineSpec
from .cli_msa import CliMsaEngine


class MuscleParams(BaseModel):
    threads: int = Field(default=1, ge=1, le=64)


SPEC = EngineSpec(
    id="muscle",
    name="MUSCLE v5",
    version="5.3",
    capabilities=("msa",),
    molecules=("dna", "rna", "protein"),
    platforms=("any",),
    formats_in=("fasta",),
    formats_out=("fasta", "json", "csv", "text"),
    inputs_min=2,
    inputs_max=5000,
    licence="GPL-3.0",
    commercial_ok=True,
    citation="Edgar 2022, Muscle5: High-accuracy alignment ensembles enable unbiased assessments of sequence homology and phylogeny. Nat Commun 13:6968",
    citation_url="https://github.com/rcedgar/muscle",
    executable="muscle",
    version_args=("-version",),
    presets={
        "default": {"description": "MUSCLE v5 super5 alignment", "params": {"threads": 1}},
    },
    notes=(
        "GPL-3.0 engine invoked as a separate process; it is not linked into the application. "
        "Commercial use is permitted; redistribution of the binary carries GPL source obligations. "
        "MUSCLE is a strong second opinion when MAFFT's heuristics disagree."
    ),
)


class MuscleEngine(CliMsaEngine):
    spec = SPEC
    params_model = MuscleParams
    output_to_stdout = False

    def _parse_version(self, text: str) -> str:
        m = re.search(r"muscle\s+(\d+\.\d+(?:\.\d+)?)", text, re.IGNORECASE)
        if m:
            return m.group(1)
        m = re.search(r"(\d+\.\d+(?:\.\d+)?)", text)
        return m.group(1) if m else text.strip()[:80]

    params_schema = MuscleParams.model_json_schema()

    def build_argv(self, params: dict, input_path: Path, output_path: Path) -> list[str]:
        p = MuscleParams(**params)
        return [
            "muscle",
            "-align", str(input_path),
            "-output", str(output_path),
            "-threads", str(p.threads),
        ]
