from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Configure an isolated data directory before seqal modules are imported: several
# modules cache settings at import time.
_DATA = Path(tempfile.mkdtemp(prefix="seqal-tests-"))
os.environ.setdefault("SEQAL_DATA_DIR", str(_DATA))
os.environ.setdefault("SEQAL_AUTH_MODE", "dev")
os.environ.setdefault("SEQAL_RUN_TIMEOUT_SECONDS", "600")

SRC = Path(__file__).resolve().parents[1] / "services" / "api" / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def examples_dir(repo_root: Path) -> Path:
    return repo_root / "data" / "examples"


@pytest.fixture(scope="session")
def tmp_data_dir() -> Path:
    return _DATA
