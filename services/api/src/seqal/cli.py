from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import __version__
from .config import REPO_ROOT, get_settings, tool_env


def cmd_doctor(_args: argparse.Namespace) -> int:
    from .engines.registry import catalog

    settings = get_settings()
    print(f"SEQ-HELIX {__version__} (research use only)")
    print(f"repository   {REPO_ROOT}")
    print(f"data dir     {settings.data_dir}")
    print(f"database     {settings.db_url}")
    print(f"executor     {settings.executor}")
    print(f"auth mode    {settings.auth_mode}")
    print(f"web bundle   {'present' if (REPO_ROOT / 'apps/web/dist/index.html').exists() else 'missing (run bin/seqal build)'}")
    print()
    print("Engines")
    ok = True
    env = tool_env(settings)
    for engine in catalog():
        status = "available" if engine["available"] else "UNAVAILABLE"
        version = engine["resolved_version"] or engine["version_pin"]
        print(f"  {engine['id']:<10} {status:<12} {version:<10} {engine['licence']['spdx']}")
        if not engine["available"]:
            ok = False
            print(f"             {engine['unavailable_reason']}")
    print()
    print(f"PATH for engines: {env['PATH']}")
    for exe in ("mafft", "muscle"):
        found = shutil.which(exe, path=env["PATH"])
        print(f"  {exe:<10} {found or 'not found'}")
    return 0 if ok else 1


def cmd_catalog(_args: argparse.Namespace) -> int:
    import json

    from .engines.registry import catalog

    print(json.dumps(catalog(), indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    print(f"SEQ-HELIX {__version__} — research use only — http://{args.host}:{args.port}")
    uvicorn.run(
        "seqal.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        workers=1,  # the in-process queue is per-process
        log_level=args.log_level,
    )
    return 0


def cmd_version(_args: argparse.Namespace) -> int:
    print(__version__)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="seqal-cli", description="SEQ-HELIX command line")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="check engines, data dir and configuration")
    doctor.set_defaults(func=cmd_doctor)

    cat = sub.add_parser("catalog", help="print the engine catalog as JSON")
    cat.set_defaults(func=cmd_catalog)

    serve = sub.add_parser("serve", help="run the API and bundled web UI")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8010)
    serve.add_argument("--reload", action="store_true")
    serve.add_argument("--log-level", default="info")
    serve.set_defaults(func=cmd_serve)

    ver = sub.add_parser("version", help="print the version")
    ver.set_defaults(func=cmd_version)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
