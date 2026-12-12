from __future__ import annotations

import hashlib
import hmac
import json
import tempfile
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Header, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc

from .. import __version__
from ..alignment import window as window_view
from ..bio.detect import detect_file, detect_text
from ..bio.formats import SequenceFormatError
from ..config import REPO_ROOT, get_settings
from ..db import Artifact, AuditEvent, FileObject, Project, Run, RunEvent, get_engine, session_scope
from ..engines.registry import catalog, get_engine as get_engine_adapter
from ..errors import Problem, not_found
from ..exports import render as render_mod
from ..exports.service import export as export_service
from ..runs import service as runs_service
from ..storage import LocalStorage, sha256_file

router = APIRouter(prefix="/api/v1")
settings = get_settings()
storage = LocalStorage()

RUO = True


def actor(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None),
) -> str:
    if settings.auth_mode == "api_key":
        provided = x_api_key or ""
        if not provided and authorization and authorization.lower().startswith("bearer "):
            provided = authorization[7:].strip()
        if not settings.api_key or not hmac.compare_digest(provided, settings.api_key):
            raise Problem(401, "auth.invalid", "Authentication required", "Provide a valid API key.")
        return "api-key"
    return "dev"


def audit(act: str, action: str, obj_type: str, obj_id: str, detail: dict | None = None) -> None:
    with session_scope() as s:
        s.add(AuditEvent(actor=act, action=action, object_type=obj_type, object_id=obj_id, detail=detail or {}))


def default_project(s) -> Project:
    p = s.query(Project).filter_by(slug="default").first()
    if p is None:
        p = Project(id=str(uuid.uuid4()), slug="default", name="Default project")
        s.add(p)
        s.flush()
    return p


def resolve_project(s, project_id: str | None) -> Project:
    if not project_id:
        return default_project(s)
    p = s.get(Project, project_id)
    if p is None:
        raise not_found("Project", project_id)
    return p


# ---------------------------------------------------------------- serializers

def file_dict(fo: FileObject) -> dict:
    return {
        "id": fo.id,
        "project_id": fo.project_id,
        "sha256": fo.sha256,
        "size_bytes": fo.size_bytes,
        "format": fo.format,
        "compression": fo.compression,
        "molecule": fo.molecule,
        "n_records": fo.n_records,
        "total_bases": fo.total_bases,
        "max_length": fo.max_length,
        "original_name": fo.original_name,
        "created_at": fo.created_at.isoformat(),
    }


def artifact_dict(a: Artifact) -> dict:
    return {
        "id": a.id,
        "run_id": a.run_id,
        "role": a.role,
        "format": a.format,
        "filename": a.filename,
        "size_bytes": a.size_bytes,
        "sha256": a.sha256,
        "metadata": a.meta or {},
        "content_url": f"/api/v1/artifacts/{a.id}/content",
    }


def run_dict(run: Run) -> dict:
    return {
        "id": run.id,
        "project_id": run.project_id,
        "engine": run.engine_id,
        "engine_version": run.engine_version,
        "status": run.status,
        "params": run.params,
        "params_sha256": run.params_sha256,
        "inputs": run.inputs,
        "recommendation": run.recommendation,
        "override_reason": run.override_reason,
        "reproduction_drift": run.reproduction_drift,
        "error": run.error,
        "resource_request": run.resource_request,
        "resource_used": run.resource_used,
        "created_at": run.created_at.isoformat(),
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "events_url": f"/api/v1/runs/{run.id}/events",
        "provenance_url": f"/api/v1/runs/{run.id}/provenance",
        "ruo": RUO,
    }


# ---------------------------------------------------------------- meta

@router.get("/health")
def health():
    from sqlalchemy import text

    db_ok = True
    try:
        with session_scope() as s:
            s.execute(text("select 1"))
    except Exception:
        db_ok = False
    engines = catalog()
    return {
        "status": "ok" if db_ok else "degraded",
        "version": __version__,
        "database": "ok" if db_ok else "error",
        "engines": len(engines),
        "engines_available": sum(1 for e in engines if e["available"]),
        "executor": settings.executor,
        "ruo": RUO,
    }


@router.get("/engines")
def list_engines(capability: str | None = None, molecule: str | None = None):
    items = catalog()
    if capability:
        items = [e for e in items if capability in e["capabilities"]]
    if molecule:
        items = [e for e in items if molecule in e["molecules"]]
    return {"items": items}


@router.get("/engines/{engine_id}")
def engine_detail(engine_id: str):
    for e in catalog():
        if e["id"] == engine_id:
            return e
    raise not_found("Engine", engine_id)


@router.get("/presets")
def presets():
    items = []
    for e in catalog():
        for name, preset in e["presets"].items():
            items.append({
                "id": f"{e['id']}:{name}",
                "engine_id": e["id"],
                "name": name,
                "description": preset.get("description", ""),
                "params": preset.get("params", {}),
            })
    return {"items": items}


# ---------------------------------------------------------------- projects

class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=64)
    description: str | None = None


@router.get("/projects")
def list_projects(act: str = Depends(actor)):
    with session_scope() as s:
        rows = s.query(Project).order_by(Project.created_at).all()
        return {"items": [{"id": p.id, "slug": p.slug, "name": p.name,
                           "description": p.description, "created_at": p.created_at.isoformat()} for p in rows]}


@router.post("/projects", status_code=201)
def create_project(body: ProjectCreate, act: str = Depends(actor)):
    slug = body.slug or body.name.lower().replace(" ", "-")[:64]
    with session_scope() as s:
        if s.query(Project).filter_by(slug=slug).first():
            raise Problem(409, "project.exists", "Project slug already exists", f"'{slug}' is taken.")
        p = Project(id=str(uuid.uuid4()), slug=slug, name=body.name, description=body.description)
        s.add(p)
        s.flush()
        out = {"id": p.id, "slug": p.slug, "name": p.name, "description": p.description,
               "created_at": p.created_at.isoformat()}
    audit(act, "project.create", "project", out["id"], {"slug": slug})
    return out


# ---------------------------------------------------------------- detection

class DetectText(BaseModel):
    text: str = Field(min_length=1, max_length=20_000_000)
    hint: str | None = None


@router.post("/detect")
def detect_pasted(body: DetectText, act: str = Depends(actor)):
    try:
        payload, _ = detect_text(body.text, settings.data_dir / "tmp")
    except SequenceFormatError as exc:
        raise Problem(422, exc.code, "Could not parse the sequence text", exc.message, exc.hint) from exc
    except ValueError as exc:
        raise Problem(422, "input.empty", "No sequence text", str(exc)) from exc
    return payload


# ---------------------------------------------------------------- files

@router.post("/files", status_code=201)
async def upload_file(
    file: UploadFile = File(...),
    project_id: str | None = Query(default=None),
    role: str = Query(default="reads"),
    act: str = Depends(actor),
):
    tmpdir = settings.data_dir / "tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    max_bytes = settings.max_upload_mb * 1024 * 1024
    digest = hashlib.sha256()
    size = 0
    with tempfile.NamedTemporaryFile("wb", dir=tmpdir, delete=False, suffix=".upload") as fh:
        tmp_path = Path(fh.name)
        while True:
            chunk = await file.read(2 * 1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                fh.close()
                tmp_path.unlink(missing_ok=True)
                raise Problem(
                    413,
                    "input.too_large",
                    "Upload exceeds the limit",
                    f"{size} bytes exceeds the {settings.max_upload_mb} MB Phase 1 limit.",
                    "Use a smaller file or raise SEQAL_MAX_UPLOAD_MB.",
                )
            digest.update(chunk)
            fh.write(chunk)
    sha = digest.hexdigest()

    try:
        payload, _ = detect_file(tmp_path)
    except SequenceFormatError as exc:
        tmp_path.unlink(missing_ok=True)
        raise Problem(422, exc.code, "Unsupported or malformed input", exc.message, exc.hint) from exc

    with session_scope() as s:
        project = resolve_project(s, project_id)
        existing = (
            s.query(FileObject)
            .filter(FileObject.project_id == project.id, FileObject.sha256 == sha)
            .first()
        )
        if existing:
            tmp_path.unlink(missing_ok=True)
            return file_dict(existing)
        key, stored_size = storage.put_file(tmp_path, sha)
        tmp_path.unlink(missing_ok=True)
        fo = FileObject(
            id=str(uuid.uuid4()),
            project_id=project.id,
            sha256=sha,
            size_bytes=stored_size,
            format=payload["format"],
            compression=payload["compression"],
            molecule=payload["molecule"],
            n_records=payload["n_records"],
            total_bases=payload["lengths"]["total_bases"],
            max_length=payload["lengths"]["max"],
            original_name=file.filename,
            object_key=key,
        )
        s.add(fo)
        s.flush()
        out = file_dict(fo)
    audit(act, "file.upload", "file", out["id"], {"sha256": sha, "size": size, "role": role})
    return out


@router.get("/examples")
def list_examples(act: str = Depends(actor)):
    """Bundled, versioned example datasets (identified by content hash)."""
    exdir = REPO_ROOT / "data" / "examples"
    suffixes = {".fa", ".fasta", ".fna", ".faa", ".fq", ".fastq"}
    digests: dict[str, str] = {}
    if exdir.exists():
        for path in sorted(exdir.iterdir()):
            if path.is_file() and path.suffix.lower() in suffixes:
                digests[sha256_file(path)] = path.name
    if not digests:
        return {"items": []}
    with session_scope() as s:
        rows = (
            s.query(FileObject)
            .filter(FileObject.sha256.in_(list(digests)))
            .order_by(FileObject.original_name)
            .all()
        )
        seen: set[str] = set()
        items = []
        for row in rows:
            if row.sha256 in seen:
                continue
            seen.add(row.sha256)
            items.append(file_dict(row))
    return {"items": items}


@router.get("/files")
def list_files(
    project_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    act: str = Depends(actor),
):
    with session_scope() as s:
        q = s.query(FileObject)
        if project_id:
            q = q.filter(FileObject.project_id == project_id)
        rows = q.order_by(desc(FileObject.created_at)).limit(limit).all()
        return {"items": [file_dict(f) for f in rows]}


@router.get("/files/{file_id}")
def get_file(file_id: str, act: str = Depends(actor)):
    with session_scope() as s:
        fo = s.get(FileObject, file_id)
        if fo is None:
            raise not_found("File", file_id)
        return file_dict(fo)


@router.get("/files/{file_id}/content")
def get_file_content(file_id: str, act: str = Depends(actor)):
    with session_scope() as s:
        fo = s.get(FileObject, file_id)
        if fo is None:
            raise not_found("File", file_id)
        path = storage.path(fo.object_key)
        name = fo.original_name or f"{file_id}.fa"
    audit(act, "file.download", "file", file_id)
    return FileResponse(path, filename=name, media_type="application/octet-stream")


@router.post("/files/{file_id}/detect")
def detect_stored_file(file_id: str, act: str = Depends(actor)):
    with session_scope() as s:
        fo = s.get(FileObject, file_id)
        if fo is None:
            raise not_found("File", file_id)
        path = storage.path(fo.object_key)
    try:
        payload, _ = detect_file(path)
    except SequenceFormatError as exc:
        raise Problem(422, exc.code, "Stored file could not be parsed", exc.message, exc.hint) from exc
    return payload


# ---------------------------------------------------------------- runs

class InputIn(BaseModel):
    role: str = "query"
    file_id: str | None = None
    text: str | None = None


class RunCreate(BaseModel):
    project_id: str | None = None
    engine: str
    params: dict = Field(default_factory=dict)
    inputs: list[InputIn] = Field(min_length=1)
    recommendation: dict | None = None
    override_reason: str | None = None


@router.post("/runs", status_code=202)
def create_run(body: RunCreate, act: str = Depends(actor)):
    with session_scope() as s:
        project = resolve_project(s, body.project_id)
        project_id = project.id
    try:
        run_id = runs_service.create_run(
            project_id=project_id,
            engine_id=body.engine,
            params=body.params,
            inputs=[i.model_dump() for i in body.inputs],
            recommendation=body.recommendation,
            override_reason=body.override_reason,
            created_by=act,
        )
    except Problem:
        raise
    except ValueError as exc:
        raise Problem(422, "params.invalid", "Invalid request", str(exc)) from exc
    audit(act, "run.create", "run", run_id, {"engine": body.engine})
    with session_scope() as s:
        run = s.get(Run, run_id)
        return run_dict(run)


@router.get("/runs")
def list_runs(
    project_id: str | None = None,
    status: str | None = None,
    engine: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    act: str = Depends(actor),
):
    with session_scope() as s:
        q = s.query(Run)
        if project_id:
            q = q.filter(Run.project_id == project_id)
        if status:
            q = q.filter(Run.status == status)
        if engine:
            q = q.filter(Run.engine_id == engine)
        rows = q.order_by(desc(Run.created_at)).limit(limit).all()
        return {"items": [run_dict(r) for r in rows], "next_cursor": None}


@router.get("/runs/{run_id}")
def get_run(run_id: str, act: str = Depends(actor)):
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise not_found("Run", run_id)
        return run_dict(run)


@router.delete("/runs/{run_id}", status_code=202)
def cancel_run(run_id: str, act: str = Depends(actor)):
    runs_service.cancel_run(run_id)
    audit(act, "run.cancel", "run", run_id)
    with session_scope() as s:
        return run_dict(s.get(Run, run_id))


@router.get("/runs/{run_id}/events")
def run_events(run_id: str, act: str = Depends(actor)):
    with session_scope() as s:
        if s.get(Run, run_id) is None:
            raise not_found("Run", run_id)
    return StreamingResponse(_event_stream(run_id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _event_stream(run_id: str):
    last = 0
    while True:
        with session_scope() as s:
            events = (
                s.query(RunEvent)
                .filter(RunEvent.run_id == run_id, RunEvent.id > last)
                .order_by(RunEvent.id)
                .limit(200)
                .all()
            )
            payloads = [(e.id, e.kind, e.payload) for e in events]
            run = s.get(Run, run_id)
            status = run.status if run else "failed"
        for event_id, kind, payload in payloads:
            last = event_id
            yield f"id: {event_id}\nevent: {kind}\ndata: {json.dumps(payload)}\n\n"
        if status in ("succeeded", "failed", "cancelled") and not payloads:
            yield "event: end\ndata: {}\n\n"
            break
        time.sleep(0.35)


@router.get("/runs/{run_id}/provenance")
def get_provenance(run_id: str, act: str = Depends(actor)):
    with session_scope() as s:
        if s.get(Run, run_id) is None:
            raise not_found("Run", run_id)
    path = settings.data_dir / "runs" / run_id / "provenance.json"
    if not path.exists():
        raise Problem(409, "provenance.pending", "Provenance is not available yet",
                      "The run has not finished successfully.")
    text = path.read_text(encoding="utf-8")
    doc = json.loads(text)
    doc["document_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return doc


@router.post("/runs/{run_id}/rerun", status_code=202)
def rerun(run_id: str, act: str = Depends(actor)):
    new_id = runs_service.rerun(run_id, created_by=act)
    audit(act, "run.rerun", "run", new_id, {"parent": run_id})
    with session_scope() as s:
        return run_dict(s.get(Run, new_id))


@router.get("/runs/{run_id}/artifacts")
def list_artifacts(run_id: str, act: str = Depends(actor)):
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise not_found("Run", run_id)
        return {"items": [artifact_dict(a) for a in run.artifacts]}


# ---------------------------------------------------------------- artifacts

def _artifact_or_404(s, artifact_id: str) -> Artifact:
    art = s.get(Artifact, artifact_id)
    if art is None:
        raise not_found("Artifact", artifact_id)
    return art


@router.get("/artifacts/{artifact_id}")
def get_artifact(artifact_id: str, act: str = Depends(actor)):
    with session_scope() as s:
        return artifact_dict(_artifact_or_404(s, artifact_id))


@router.get("/artifacts/{artifact_id}/content")
def artifact_content(artifact_id: str, download: bool = False, act: str = Depends(actor)):
    with session_scope() as s:
        art = _artifact_or_404(s, artifact_id)
        path = Path(art.path)
        filename = art.filename
        media = render_mod.MIME.get(art.format, "application/octet-stream")
    if not path.exists():
        raise Problem(410, "artifact.missing", "Artifact file is missing", "The stored result was removed.")
    audit(act, "artifact.download", "artifact", artifact_id)
    headers = {"Content-Disposition": f'{"attachment" if download else "inline"}; filename="{filename}"'}
    return FileResponse(path, media_type=media, headers=headers)


@router.get("/artifacts/{artifact_id}/window")
def artifact_window(
    artifact_id: str,
    row_start: int = Query(default=0, ge=0),
    row_count: int = Query(default=100, ge=1, le=500),
    col_start: int = Query(default=0, ge=0),
    col_count: int = Query(default=5000, ge=1, le=20000),
    act: str = Depends(actor),
):
    with session_scope() as s:
        art = _artifact_or_404(s, artifact_id)
        if art.role != "alignment" or art.format != "fasta":
            raise Problem(422, "window.unsupported", "Windowing needs an alignment artifact",
                          f"Artifact role={art.role}, format={art.format}.")
        path = art.path
        meta = art.meta or {}
    from ..alignment import load_alignment

    records = load_alignment(path)
    payload = window_view(records, row_start, row_count, col_start, col_count)
    payload["artifact_id"] = artifact_id
    payload["molecule"] = meta.get("molecule")
    return payload


class ExportRequest(BaseModel):
    format: str


@router.post("/artifacts/{artifact_id}/exports")
def export_artifact(artifact_id: str, body: ExportRequest, act: str = Depends(actor)):
    with session_scope() as s:
        art = _artifact_or_404(s, artifact_id)
        if art.role not in ("alignment",):
            raise Problem(422, "export.unsupported", "Only alignment artifacts can be exported",
                          f"Artifact role is {art.role}.")
        path = art.path
        fmt = body.format.lower()
    payload, filename, media = export_service(artifact_id, path, fmt)
    audit(act, "artifact.export", "artifact", artifact_id, {"format": fmt})
    return Response(
        content=payload,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Seqal-Export-Format": fmt,
        },
    )


@router.get("/audit")
def audit_log(limit: int = Query(default=100, ge=1, le=500), act: str = Depends(actor)):
    with session_scope() as s:
        rows = s.query(AuditEvent).order_by(desc(AuditEvent.id)).limit(limit).all()
        return {"items": [{
            "id": e.id, "occurred_at": e.occurred_at.isoformat(), "actor": e.actor,
            "action": e.action, "object_type": e.object_type, "object_id": e.object_id,
            "detail": e.detail,
        } for e in rows]}
