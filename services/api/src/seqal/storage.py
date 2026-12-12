from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from .config import get_settings


class LocalStorage:
    """Content-addressed blob store on the local filesystem.

    The interface mirrors S3 (put/get/path) so it can be swapped for MinIO/S3 in the
    compose profile without touching callers.
    """

    def __init__(self, root: Path | None = None):
        self.root = Path(root or (get_settings().data_dir / "blobs"))
        self.root.mkdir(parents=True, exist_ok=True)

    def key_for(self, sha256: str) -> str:
        return f"{sha256[:2]}/{sha256}"

    def path(self, key: str) -> Path:
        return self.root / key

    def put_file(self, src: Path, sha256: str) -> tuple[str, int]:
        key = self.key_for(sha256)
        dest = self.path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            tmp = dest.with_suffix(".tmp")
            shutil.copyfile(src, tmp)
            tmp.replace(dest)
        return key, dest.stat().st_size

    def put_bytes(self, data: bytes) -> tuple[str, str, int]:
        digest = hashlib.sha256(data).hexdigest()
        key = self.key_for(digest)
        dest = self.path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            dest.write_bytes(data)
        return digest, key, len(data)

    def open(self, key: str):
        return open(self.path(key), "rb")


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()
