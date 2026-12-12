from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .base import EngineSpec
from .cli_msa import CliMsaEngine


class MafftParams(BaseModel):
    strategy: Literal["auto", "linsi", "einsi", "ginsi", "fftns1", "fftns2"] = "auto"
    maxiterate: int | None = Field(default=None, ge=0, le=1000)
    threads: int = Field(default=1, ge=1, le=64)
    amino: bool | None = None
    adjustdirection: bool = False
    op: float | None = Field(default=None, ge=0, le=100)
    ep: float | None = Field(default=None, ge=0, le=100)


SPEC = EngineSpec(
    id="mafft",
    name="MAFFT",
    version="7.526",
    capabilities=("msa",),
    molecules=("dna", "rna", "protein"),
    platforms=("any",),
    formats_in=("fasta",),
    formats_out=("fasta", "json", "csv", "text"),
    inputs_min=3,
    inputs_max=5000,
    licence="BSD-3-Clause",
    commercial_ok=True,
    citation="Katoh & Standley 2013, MAFFT multiple sequence alignment software version 7. Mol Biol Evol 30:772",
    citation_url="https://mafft.cbrc.jp/alignment/software/",
    executable="mafft",
    version_args=("--version",),
    presets={
        "auto": {"description": "MAFFT --auto: picks FFT-NS-2 / L-INS-i / G-INS-i from input size", "params": {"strategy": "auto"}},
        "linsi": {"description": "L-INS-i: accurate, ≤200 sequences", "params": {"strategy": "linsi", "maxiterate": 1000}},
        "fftns2": {"description": "FFT-NS-2: fast, large alignments", "params": {"strategy": "fftns2"}},
    },
    notes="Runs the pinned MAFFT binary; version is captured from `mafft --version`.",
)


class MafftEngine(CliMsaEngine):
    spec = SPEC
    params_model = MafftParams

    def _parse_version(self, text: str) -> str:
        m = re.search(r"v(\d+\.\d+(?:\.\d+)?)", text)
        if m:
            return m.group(1)
        return text.strip()[:80]

    params_schema = MafftParams.model_json_schema()

    def build_argv(self, params: dict, input_path: Path, output_path: Path) -> list[str]:
        p = MafftParams(**params)
        argv: list[str] = ["mafft"]
        if p.threads > 1:
            argv += ["--thread", str(p.threads)]
        if p.strategy == "auto":
            argv.append("--auto")
        elif p.strategy == "linsi":
            argv += ["--localpair", "--maxiterate", str(p.maxiterate if p.maxiterate is not None else 1000)]
        elif p.strategy == "einsi":
            argv += ["--genafpair", "--maxiterate", str(p.maxiterate if p.maxiterate is not None else 1000)]
        elif p.strategy == "ginsi":
            argv += ["--globalpair", "--maxiterate", str(p.maxiterate if p.maxiterate is not None else 1000)]
        elif p.strategy == "fftns1":
            argv += ["--retree", "1"]
        elif p.strategy == "fftns2":
            argv += ["--retree", "2"]
        if p.amino is True:
            argv.append("--amino")
        elif p.amino is False:
            argv.append("--nuc")
        if p.adjustdirection:
            argv.append("--adjustdirection")
        if p.op is not None:
            argv += ["--op", f"{p.op:g}"]
        if p.ep is not None:
            argv += ["--ep", f"{p.ep:g}"]
        argv.append(str(input_path))
        return argv
