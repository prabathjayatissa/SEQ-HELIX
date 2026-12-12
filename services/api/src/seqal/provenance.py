from __future__ import annotations

import json
import platform
import socket
from datetime import datetime, timezone
from pathlib import Path

from . import __version__


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_provenance(
    *,
    run_id: str,
    status: str,
    engine_id: str,
    engine_version: str,
    engine_meta: dict,
    params: dict,
    inputs: list[dict],
    outputs: list[dict],
    recommendation: dict | None,
    override_reason: str | None,
    timing: dict,
    executor: dict | None = None,
    extra: dict | None = None,
) -> dict:
    params_hash = sha256_text(canonical_json(params))
    doc = {
        "schema": "seqal.provenance/1",
        "run_id": run_id,
        "application": {
            "version": __version__,
            "git_commit": None,
            "image_digest": None,
        },
        "engine": {
            "id": engine_id,
            "version": engine_version,
            "resolved_version": engine_version,
            **engine_meta,
        },
        "parameters": params,
        "parameters_sha256": params_hash,
        "inputs": inputs,
        "recommendation": recommendation,
        "override_reason": override_reason,
        "executor": executor
        or {
            "kind": "local-subprocess",
            "host": socket.gethostname(),
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
        "timing": timing,
        "outputs": outputs,
        "status": status,
        "ruo": True,
        "generated_at": now_iso(),
    }
    if extra:
        doc["extra"] = extra
    return doc


def write_provenance(run_dir: Path, doc: dict) -> tuple[Path, str]:
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(doc, indent=2, sort_keys=True)
    path = run_dir / "provenance.json"
    path.write_text(payload, encoding="utf-8")
    return path, sha256_text(payload)
