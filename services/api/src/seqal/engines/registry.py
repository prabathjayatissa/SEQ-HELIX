from __future__ import annotations

from .base import Engine, EngineUnavailable
from .mafft import MafftEngine
from .muscle import MuscleEngine
from .parasail_engine import ParasailEngine

_ENGINES: dict[str, Engine] = {
    e.spec.id: e for e in (ParasailEngine(), MafftEngine(), MuscleEngine())
}


def all_engines() -> list[Engine]:
    return list(_ENGINES.values())


def get_engine(engine_id: str) -> Engine:
    try:
        return _ENGINES[engine_id]
    except KeyError:
        raise EngineUnavailable(
            f"Unknown engine '{engine_id}'. Available: {', '.join(sorted(_ENGINES))}"
        ) from None


def catalog() -> list[dict]:
    out = []
    for engine in _ENGINES.values():
        available, reason = engine.available()
        version = engine.resolved_version() if available else None
        schema = getattr(engine, "params_schema", {})
        out.append(engine.spec.as_dict(available, version, reason, schema))
    return out
