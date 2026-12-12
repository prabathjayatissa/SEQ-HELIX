from __future__ import annotations

import shutil
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from ..bio.detect import detect_file
from ..bio.formats import SequenceFormatError, parse_any
from ..config import get_settings, tool_env
from ..db import Artifact, FileObject, Run, session_scope
from ..engines.base import EngineFailed, InputData, RunContext
from ..engines.registry import get_engine
from ..errors import Problem, not_found, quota
from ..provenance import build_provenance, canonical_json, sha256_text, write_provenance
from ..storage import LocalStorage, sha256_file
from . import events

_settings = get_settings()
_storage = LocalStorage()
_executor = ThreadPoolExecutor(max_workers=_settings.run_workers, thread_name_prefix="seqal-run")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _run_dir(run_id: str) -> Path:
    p = _settings.data_dir / "runs" / run_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def _ensure_file(s, project_id: str, file_id: str) -> FileObject:
    fo = s.get(FileObject, file_id)
    if fo is None or fo.project_id != project_id:
        raise not_found("File", file_id)
    return fo


def _store_text_input(s, project_id: str, role: str, text: str) -> dict:
    if not text.strip():
        raise Problem(422, "input.empty", "Empty sequence input", "A pasted sequence block was empty.")
    if len(text) > 20_000_000:
        raise quota("input.too_large", "Pasted input is too large", "Paste at most 20 million characters.")
    tmpdir = _settings.data_dir / "tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".fa", dir=tmpdir, delete=False, encoding="utf-8") as fh:
        fh.write(text)
        tmp_path = Path(fh.name)
    try:
        payload, records = detect_file(tmp_path)
        digest, key, size = _storage.put_bytes(tmp_path.read_bytes())
    finally:
        tmp_path.unlink(missing_ok=True)

    existing = (
        s.query(FileObject)
        .filter(FileObject.project_id == project_id, FileObject.sha256 == digest)
        .first()
    )
    if existing is not None:
        return {
            "role": role,
            "file_id": existing.id,
            "sha256": existing.sha256,
            "size_bytes": existing.size_bytes,
            "format": existing.format,
            "n_records": existing.n_records,
            "total_bases": existing.total_bases,
            "max_length": existing.max_length,
        }

    fo = FileObject(
        id=str(uuid.uuid4()),
        project_id=project_id,
        sha256=digest,
        size_bytes=size,
        format=payload["format"],
        compression="none",
        molecule=payload["molecule"],
        n_records=payload["n_records"],
        total_bases=payload["lengths"]["total_bases"],
        max_length=payload["lengths"]["max"],
        original_name=f"pasted-{role}.fa",
        object_key=key,
    )
    s.add(fo)
    s.flush()
    return {"role": role, "file_id": fo.id, "sha256": digest, "size_bytes": size,
            "format": fo.format, "n_records": fo.n_records, "total_bases": fo.total_bases,
            "max_length": fo.max_length}


def create_run(
    *,
    project_id: str,
    engine_id: str,
    params: dict,
    inputs: list[dict],
    recommendation: dict | None = None,
    override_reason: str | None = None,
    created_by: str = "dev",
    parent_run_id: str | None = None,
) -> str:
    engine = get_engine(engine_id)
    ok, reason = engine.available()
    if not ok:
        raise Problem(
            422,
            "engine.unavailable",
            f"{engine.spec.name} is not available on this host",
            reason or "The engine executable could not be run.",
            "Run `seqal doctor` or install the pinned engine.",
        )
    try:
        normalised = engine.validate(params or {})
    except ValueError as exc:
        raise Problem(422, "params.invalid", "Invalid engine parameters", str(exc),
                      "See GET /api/v1/engines/{id} for the parameter schema.") from exc

    if not inputs:
        raise Problem(422, "input.missing", "No inputs", "Provide at least one input file or sequence text.")

    resolved: list[dict] = []
    total_records = 0
    max_len = 0
    with session_scope() as s:
        for item in inputs:
            role = str(item.get("role", "query"))
            if item.get("file_id"):
                fo = _ensure_file(s, project_id, item["file_id"])
                resolved.append({
                    "role": role, "file_id": fo.id, "sha256": fo.sha256, "size_bytes": fo.size_bytes,
                    "format": fo.format, "n_records": fo.n_records, "total_bases": fo.total_bases,
                    "max_length": fo.max_length,
                })
                total_records += fo.n_records
                max_len = max(max_len, fo.max_length)
            elif item.get("text"):
                rec = _store_text_input(s, project_id, role, item["text"])
                resolved.append(rec)
                total_records += rec["n_records"]
                max_len = max(max_len, rec["max_length"])
            else:
                raise Problem(422, "input.invalid", "Invalid input reference",
                              "Each input needs either file_id or text.")

        if total_records < engine.spec.inputs_min:
            raise Problem(
                422,
                "input.too_few",
                f"{engine.spec.name} needs at least {engine.spec.inputs_min} sequences",
                f"The inputs contain {total_records} sequences.",
                "Add more sequences or choose a pairwise engine.",
            )
        if total_records > engine.spec.inputs_max:
            raise Problem(
                422,
                "input.too_many",
                f"{engine.spec.name} accepts at most {engine.spec.inputs_max} sequences per run",
                f"The inputs contain {total_records} sequences.",
                "Subset the sequences or split the run.",
            )

        cells = total_records * max(max_len, 1)
        if "msa" in engine.spec.capabilities and cells > _settings.max_alignment_cells:
            raise quota(
                "quota.exceeded",
                "Alignment is larger than the configured limit",
                f"{total_records} sequences x {max_len} columns exceeds {_settings.max_alignment_cells:,} cells.",
                "Subset the input or use windowed analysis.",
            )

        run_id = str(uuid.uuid4())
        run = Run(
            id=run_id,
            project_id=project_id,
            parent_run_id=parent_run_id,
            engine_id=engine_id,
            engine_version=engine.resolved_version(),
            status="queued",
            params=normalised,
            params_sha256=sha256_text(canonical_json(normalised)),
            inputs=resolved,
            recommendation=recommendation,
            override_reason=override_reason,
            resource_request={"max_cells": cells, "timeout_s": _settings.run_timeout_seconds},
            created_by=created_by,
        )
        s.add(run)
        s.flush()
        run_id = run.id

    events.emit(run_id, "progress", {"stage": "queued", "pct": 0, "message": "Run queued"})
    _executor.submit(_execute, run_id)
    return run_id


def _load_inputs(run: Run) -> list[InputData]:
    workdir = _run_dir(run.id) / "work"
    indir = workdir / "in"
    indir.mkdir(parents=True, exist_ok=True)
    inputs: list[InputData] = []
    with session_scope() as s:
        for idx, ref in enumerate(run.inputs):
            fo = s.get(FileObject, ref["file_id"])
            if fo is None:
                raise EngineFailed(f"Input file {ref['file_id']} disappeared before execution.")
            ext = ".fa" if fo.format == "fasta" else ".fq"
            dest = indir / f"{idx:02d}_{ref['role']}{ext}"
            shutil.copyfile(_storage.path(fo.object_key), dest)
            _, records = parse_any(dest)
            inputs.append(InputData(role=ref["role"], path=dest, records=records, sha256=fo.sha256))
    return inputs


def _execute(run_id: str) -> None:
    started_at = utcnow()
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None or run.status != "queued":
            return
        run.status = "running"
        run.started_at = started_at
        run_id_local = run.id
        engine_id = run.engine_id
        params = dict(run.params)
        project_id = run.project_id
        recommendation = run.recommendation
        override_reason = run.override_reason
        inputs_meta = list(run.inputs)
        parent_run_id = run.parent_run_id

    engine = get_engine(engine_id)
    events.emit(run_id, "progress", {"stage": "prepare", "pct": 5, "message": "Preparing inputs"})
    try:
        inputs = _load_inputs(run)
        workdir = _run_dir(run_id) / "work"
        ctx = RunContext(
            run_id=run_id,
            workdir=workdir,
            params=params,
            inputs=inputs,
            emit=lambda kind, payload: events.emit(run_id, kind, payload),
            env=tool_env(_settings),
            timeout=_settings.run_timeout_seconds,
        )
        t0 = time.monotonic()
        drafts = engine.run(ctx)
        duration = round(time.monotonic() - t0, 3)
        resolved_version = engine.resolved_version()

        out_root = _run_dir(run_id) / "out"
        out_root.mkdir(parents=True, exist_ok=True)
        output_records = []
        with session_scope() as s:
            for draft in drafts:
                art_id = str(uuid.uuid4())
                dest_dir = out_root / art_id
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / draft.filename
                shutil.move(str(draft.path), dest)
                digest = sha256_file(dest)
                art = Artifact(
                    id=art_id,
                    run_id=run_id,
                    role=draft.role,
                    format=draft.format,
                    filename=draft.filename,
                    path=str(dest),
                    size_bytes=dest.stat().st_size,
                    sha256=digest,
                    meta=draft.meta or {},
                )
                s.add(art)
                output_records.append({
                    "artifact_id": art_id, "role": draft.role, "format": draft.format,
                    "filename": draft.filename, "sha256": digest, "size_bytes": dest.stat().st_size,
                })

            provenance = build_provenance(
                run_id=run_id,
                status="succeeded",
                engine_id=engine_id,
                engine_version=resolved_version,
                engine_meta={
                    "executable": engine.spec.executable,
                    "licence": engine.spec.licence,
                    "citation": engine.spec.citation,
                    "params_schema_hash": sha256_text(canonical_json(engine.spec.as_dict(True, resolved_version))),
                    "execution": ctx.meta,
                },
                params=params,
                inputs=[{k: v for k, v in ref.items() if k in
                         ("role", "file_id", "sha256", "size_bytes", "format", "n_records", "total_bases")}
                        for ref in inputs_meta],
                outputs=output_records,
                recommendation=recommendation,
                override_reason=override_reason,
                timing={"created": started_at.isoformat(), "finished": utcnow().isoformat(),
                        "engine_duration_s": duration},
                extra={"parent_run_id": parent_run_id},
            )
            write_provenance(_run_dir(run_id), provenance)

            run = s.get(Run, run_id)
            run.status = "succeeded"
            run.finished_at = utcnow()
            run.engine_version = resolved_version
            run.resource_used = {"duration_s": duration, "cells": None}
        events.terminal(run_id, "succeeded", f"{engine.spec.name} finished in {duration}s")
    except EngineFailed as exc:
        _fail(run_id, "engine.failed", str(exc), getattr(exc, "stderr_tail", ""), getattr(exc, "hint", ""))
    except SequenceFormatError as exc:
        _fail(run_id, exc.code, exc.message, "", exc.hint)
    except Problem as exc:
        _fail(run_id, exc.code, exc.title, exc.detail, exc.hint)
    except Exception as exc:  # pragma: no cover - last resort, never hide the failure
        _fail(run_id, "engine.failed", f"Unexpected failure: {type(exc).__name__}: {exc}", "", "")


def _fail(run_id: str, code: str, message: str, stderr_tail: str = "", hint: str = "") -> None:
    error = {"code": code, "message": message, "stderr_tail": stderr_tail[-8000:], "hint": hint}
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None:
            return
        run.status = "failed"
        run.finished_at = utcnow()
        run.error = error
    events.terminal(run_id, "failed", message, error)


def cancel_run(run_id: str) -> None:
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise not_found("Run", run_id)
        if run.status == "queued":
            run.status = "cancelled"
            run.finished_at = utcnow()
        elif run.status in ("running",):
            raise Problem(409, "run.cancel_too_late", "Run is already executing",
                          "Phase 1 can only cancel queued runs.",
                          "Wait for completion or let it finish; process-group cancellation is a Phase 1.5 item.")
        elif run.status in ("succeeded", "failed", "cancelled"):
            raise Problem(409, "run.terminal", "Run already finished", f"Status is {run.status}.")
    events.terminal(run_id, "cancelled", "Run cancelled before execution")


def rerun(run_id: str, created_by: str = "dev") -> str:
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise not_found("Run", run_id)
        return create_run(
            project_id=run.project_id,
            engine_id=run.engine_id,
            params=dict(run.params),
            inputs=[{"role": ref["role"], "file_id": ref["file_id"]} for ref in run.inputs],
            recommendation=run.recommendation,
            override_reason=run.override_reason,
            created_by=created_by,
            parent_run_id=run.id,
        )
