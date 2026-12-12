from __future__ import annotations

import time
from pathlib import Path

from ..bio.formats import SeqRecord, classify_molecule, parse_fasta
from ..config import get_settings, tool_env
from ..execution.local import probe_version, run_cli
from . import msa_common
from .base import ArtifactDraft, EngineFailed, EngineSpec, RunContext

_probe_cache: dict[str, tuple[float, bool, str]] = {}
PROBE_TTL = 10.0


class CliMsaEngine:
    """Shared behaviour for command-line MSA engines.

    Subclasses provide the spec, a params model, an argv builder and version parsing.
    Input is staged by sequence ID; output must be FASTA on stdout or in a file.
    """

    spec: EngineSpec
    params_model: type
    output_to_stdout = True

    def available(self) -> tuple[bool, str]:
        ok, version = self._probe(force=False)
        return ok, "" if ok else "Executable not runnable on this host"

    def resolved_version(self) -> str:
        ok, version = self._probe(force=False)
        return version or "unknown"

    def _probe(self, force: bool) -> tuple[bool, str]:
        now = time.monotonic()
        cached = _probe_cache.get(self.spec.id)
        if cached and not force and now - cached[0] < PROBE_TTL:
            return cached[1], cached[2]
        exe = self.spec.executable or self.spec.id
        env = tool_env(get_settings())
        if not self._find(exe, env):
            _probe_cache[self.spec.id] = (now, False, "")
            return False, ""
        ok, text = probe_version([exe, *self.spec.version_args], env)
        version = self._parse_version(text) if ok else ""
        _probe_cache[self.spec.id] = (now, ok and bool(version or text), version)
        return ok and bool(version or text), version

    @staticmethod
    def _find(exe: str, env: dict) -> bool:
        import shutil

        return shutil.which(exe, path=env.get("PATH")) is not None

    def _parse_version(self, text: str) -> str:
        return text.strip()

    def validate(self, params: dict) -> dict:
        from pydantic import ValidationError

        try:
            return self.params_model(**params).model_dump()
        except ValidationError as exc:
            raise ValueError(f"Invalid {self.spec.id} parameters: {exc.errors()}") from exc

    def build_argv(self, params: dict, input_path: Path, output_path: Path) -> list[str]:
        raise NotImplementedError

    def _stage_input(self, ctx: RunContext) -> tuple[Path, list[SeqRecord]]:
        records = [r for inp in ctx.inputs for r in inp.records]
        if len(records) < self.spec.inputs_min:
            raise EngineFailed(
                f"{self.spec.name} needs at least {self.spec.inputs_min} sequences; {len(records)} were provided.",
                hint="Add more sequences or choose a pairwise engine.",
            )
        if len(records) > self.spec.inputs_max:
            raise EngineFailed(
                f"{self.spec.name} received {len(records)} sequences; the configured maximum is {self.spec.inputs_max}.",
                hint="Subset the input or raise the engine limit in the manifest.",
            )
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        path = ctx.workdir / "input.fa"
        with open(path, "w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(f">{rec.id}\n")
                for i in range(0, len(rec.seq), 60):
                    fh.write(rec.seq[i:i + 60] + "\n")
        return path, records

    def run(self, ctx: RunContext) -> list[ArtifactDraft]:
        params = self.params_model(**ctx.params).model_dump()
        ctx.workdir = ctx.workdir.resolve()
        in_path, records = self._stage_input(ctx)
        outdir = ctx.workdir / "out"
        outdir.mkdir(parents=True, exist_ok=True)
        aln_path = (outdir / "alignment.aln.fasta").resolve()
        argv = self.build_argv(params, in_path.resolve(), aln_path)

        ctx.emit("progress", {"stage": "align", "pct": 15, "message": f"{self.spec.id} started with {len(records)} sequences"})
        started = time.monotonic()
        result = run_cli(
            argv,
            cwd=ctx.workdir,
            env=ctx.env,
            timeout=ctx.timeout,
            stdout_path=aln_path if self.output_to_stdout else None,
        )
        elapsed = round(time.monotonic() - started, 3)

        if not aln_path.exists() or aln_path.stat().st_size == 0:
            raise EngineFailed(
                f"{self.spec.id} produced no alignment.",
                stderr_tail=result.stderr_tail,
                hint="Check the engine log artifact for details.",
            )
        try:
            aligned = parse_fasta(aln_path)
        except Exception as exc:
            raise EngineFailed(
                f"{self.spec.id} output could not be parsed as FASTA: {exc}",
                stderr_tail=result.stderr_tail,
            ) from exc
        if len({len(r.seq) for r in aligned}) > 1:
            raise EngineFailed(
                f"{self.spec.id} produced rows of unequal length; the alignment is invalid.",
                stderr_tail=result.stderr_tail,
            )

        molecule, _ = classify_molecule([r.seq.replace("-", "") for r in aligned])
        summary = msa_common.summarise(aligned, molecule)
        ctx.emit("progress", {"stage": "summarise", "pct": 85, "message": "computing consensus and conservation"})

        ctx.meta.update(
            {
                "argv": result.argv,
                "executable_sha256": result.executable_sha256,
                "duration_s": elapsed,
                "exit_code": result.returncode,
            }
        )
        engine_meta = {
            "engine": self.spec.id,
            "engine_version": self.resolved_version(),
            "argv": result.argv,
            "executable_sha256": result.executable_sha256,
            "duration_s": elapsed,
            "exit_code": result.returncode,
            "molecule_detected": molecule,
        }
        drafts = msa_common.write_artifacts(ctx, aln_path, aligned, molecule, summary, engine_meta, result.stderr)
        ctx.emit("progress", {"stage": "done", "pct": 100, "message": f"{self.spec.name} finished in {elapsed}s"})
        return drafts
