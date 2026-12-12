from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from ..bio.formats import SeqRecord


@dataclass(frozen=True)
class EngineSpec:
    id: str
    name: str
    version: str
    capabilities: tuple[str, ...]
    molecules: tuple[str, ...]
    platforms: tuple[str, ...]
    formats_in: tuple[str, ...]
    formats_out: tuple[str, ...]
    inputs_min: int
    inputs_max: int
    licence: str
    commercial_ok: bool
    citation: str
    citation_url: str
    presets: dict[str, dict] = field(default_factory=dict)
    executable: str | None = None
    version_args: tuple[str, ...] = ()
    run_kind: str = "cli"
    notes: str = ""

    def as_dict(
        self,
        available: bool,
        resolved_version: str | None,
        reason: str = "",
        params_schema: dict | None = None,
    ) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "version_pin": self.version,
            "resolved_version": resolved_version,
            "available": available,
            "unavailable_reason": reason,
            "capabilities": list(self.capabilities),
            "molecules": list(self.molecules),
            "platforms": list(self.platforms),
            "formats_in": list(self.formats_in),
            "formats_out": list(self.formats_out),
            "inputs": {"min": self.inputs_min, "max": self.inputs_max},
            "licence": {
                "spdx": self.licence,
                "commercial_ok": self.commercial_ok,
                "verified_on": "2026-12-12",
            },
            "citation": self.citation,
            "citation_url": self.citation_url,
            "presets": self.presets,
            "params_schema": params_schema or {},
            "notes": self.notes,
        }


@dataclass
class InputData:
    role: str
    path: Path
    records: list[SeqRecord]
    sha256: str = ""


@dataclass
class RunContext:
    run_id: str
    workdir: Path
    params: dict
    inputs: list[InputData]
    emit: Callable[[str, dict], None]
    env: dict
    timeout: int = 1800
    meta: dict = field(default_factory=dict)


@dataclass
class ArtifactDraft:
    role: str
    format: str
    filename: str
    path: Path
    meta: dict = field(default_factory=dict)


class Engine(Protocol):
    spec: EngineSpec

    def available(self) -> tuple[bool, str]: ...

    def resolved_version(self) -> str: ...

    def validate(self, params: dict) -> dict: ...

    def run(self, ctx: RunContext) -> list[ArtifactDraft]: ...


class EngineUnavailable(RuntimeError):
    code = "engine.unavailable"


class EngineFailed(RuntimeError):
    code = "engine.failed"

    def __init__(self, message: str, stderr_tail: str = "", hint: str = ""):
        super().__init__(message)
        self.stderr_tail = stderr_tail
        self.hint = hint
