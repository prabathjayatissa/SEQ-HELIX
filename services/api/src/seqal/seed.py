from __future__ import annotations

import uuid
from pathlib import Path

from .bio.detect import detect_file
from .config import REPO_ROOT, get_settings
from .db import FileObject, Project
from .storage import LocalStorage, sha256_file


def seed_defaults(s) -> None:
    project = s.query(Project).filter_by(slug="default").first()
    if project is None:
        project = Project(id=str(uuid.uuid4()), slug="default", name="Default project",
                          description="Auto-created workspace. Phase 1 is single-user.")
        s.add(project)
        s.flush()
    _seed_examples(s, project)


def _seed_examples(s, project: Project) -> None:
    examples = REPO_ROOT / "data" / "examples"
    if not examples.exists():
        return
    storage = LocalStorage()
    allowed = {".fa", ".fasta", ".fna", ".faa", ".fq", ".fastq"}
    for path in sorted(examples.iterdir()):
        if path.is_dir() or path.suffix.lower() not in allowed:
            continue
        digest = sha256_file(path)
        existing = (
            s.query(FileObject)
            .filter(FileObject.project_id == project.id, FileObject.sha256 == digest)
            .first()
        )
        if existing:
            continue
        try:
            payload, _records = detect_file(path)
        except Exception:
            continue
        key, size = storage.put_file(path, digest)
        s.add(
            FileObject(
                id=str(uuid.uuid4()),
                project_id=project.id,
                sha256=digest,
                size_bytes=size,
                format=payload["format"],
                compression=payload["compression"],
                molecule=payload["molecule"],
                n_records=payload["n_records"],
                total_bases=payload["lengths"]["total_bases"],
                max_length=payload["lengths"]["max"],
                original_name=path.name,
                object_key=key,
            )
        )
