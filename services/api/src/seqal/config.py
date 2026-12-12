from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SEQAL_", env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    database_url: str = ""
    auth_mode: str = "dev"  # dev | api_key
    api_key: str = ""
    max_upload_mb: int = 2048
    max_inline_sequences: int = 5000
    max_alignment_cells: int = 40_000_000  # rows * columns guard
    run_timeout_seconds: int = 1800
    run_workers: int = 2
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    engine_path: str = "tools/bin"  # extra dir prepended to PATH (dev installs)
    executor: str = "local"

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'seqal.db').as_posix()}"

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir = Path(s.data_dir).resolve()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    (s.data_dir / "blobs").mkdir(exist_ok=True)
    (s.data_dir / "runs").mkdir(exist_ok=True)
    return s


def tool_env(settings: Settings) -> dict[str, str]:
    """Controlled environment for engine processes (no inherited surprises)."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "HOME": str(settings.data_dir / "tmp"),
        "TMPDIR": str(settings.data_dir / "tmp"),
        "OMP_NUM_THREADS": "1",
    }
    (settings.data_dir / "tmp").mkdir(exist_ok=True)
    if settings.engine_path:
        p = Path(settings.engine_path)
        if not p.is_absolute():
            p = REPO_ROOT / p
        parts = [str(p), *env["PATH"].split(":")]
        seen: list[str] = []
        for part in parts:
            if part and part not in seen:
                seen.append(part)
        env["PATH"] = ":".join(seen)
    return env


@dataclass(frozen=True)
class Limits:
    max_upload_bytes: int
    max_alignment_cells: int
    max_inline_sequences: int

    @classmethod
    def from_settings(cls, s: Settings) -> "Limits":
        return cls(
            max_upload_bytes=s.max_upload_mb * 1024 * 1024,
            max_alignment_cells=s.max_alignment_cells,
            max_inline_sequences=s.max_inline_sequences,
        )
