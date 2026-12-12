from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api.routes import router
from .config import REPO_ROOT, get_settings
from .db import init_db
from .engines.base import EngineUnavailable
from .errors import Problem

log = logging.getLogger("seqal")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    log.info("SEQ-HELIX %s ready; data dir %s", __version__, settings.data_dir)
    yield


app = FastAPI(
    title="SEQ-HELIX Sequence Alignment API",
    version=__version__,
    description=(
        "Research-use-only sequence alignment platform. Not for clinical diagnosis.\n\n"
        "Phase 1: intake, detection, pairwise (parasail) and multiple sequence alignment "
        "(MAFFT, MUSCLE v5), viewers, exports and provenance."
    ),
    lifespan=lifespan,
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Seqal-Export-Format"],
)

app.include_router(router)


@app.exception_handler(Problem)
async def problem_handler(request: Request, exc: Problem):
    return JSONResponse(
        status_code=exc.status,
        content=exc.to_dict(str(request.url.path)),
        media_type="application/problem+json",
    )


@app.exception_handler(EngineUnavailable)
async def engine_unavailable_handler(request: Request, exc: EngineUnavailable):
    problem = Problem(
        422,
        "engine.unavailable",
        "Engine is not available",
        str(exc),
        "List engines with GET /api/v1/engines and choose an available one.",
    )
    return JSONResponse(
        status_code=problem.status,
        content=problem.to_dict(str(request.url.path)),
        media_type="application/problem+json",
    )


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "type": "https://seqal.dev/errors/request-invalid",
            "title": "Request validation failed",
            "status": 422,
            "code": "request.invalid",
            "detail": "; ".join(
                f"{'.'.join(str(x) for x in e.get('loc', []))}: {e.get('msg', '')}" for e in exc.errors()
            ),
            "hint": "",
            "instance": str(request.url.path),
        },
        media_type="application/problem+json",
    )


_web = REPO_ROOT / "apps" / "web" / "dist"
if _web.exists():
    app.mount("/assets", StaticFiles(directory=_web / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(_web / "index.html")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        fav = _web / "favicon.svg"
        if fav.exists():
            return FileResponse(fav)
        return JSONResponse(status_code=404, content={"detail": "not found"})
else:
    @app.get("/", include_in_schema=False)
    def index_missing():
        return JSONResponse(
            status_code=200,
            content={
                "message": "SEQ-HELIX API is running. The web UI is not built yet.",
                "build": "cd apps/web && npm install && npm run build",
                "docs": "/api/docs",
                "ruo": True,
            },
        )
