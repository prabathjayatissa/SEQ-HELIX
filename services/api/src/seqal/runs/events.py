from __future__ import annotations

from ..db import RunEvent, session_scope


def emit(run_id: str, kind: str, payload: dict) -> None:
    with session_scope() as s:
        s.add(RunEvent(run_id=run_id, kind=kind, payload=payload))


def terminal(run_id: str, status: str, message: str, error: dict | None = None) -> None:
    emit(run_id, "terminal", {"status": status, "message": message, "error": error, "pct": 100})
