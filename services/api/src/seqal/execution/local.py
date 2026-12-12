from __future__ import annotations

import hashlib
import os
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from ..engines.base import EngineFailed

MAX_CAPTURE = 1_000_000


@dataclass
class CliResult:
    argv: list[str]
    returncode: int
    stdout: str
    stderr: str
    duration_s: float
    executable_path: str | None
    executable_sha256: str | None

    @property
    def stderr_tail(self) -> str:
        return self.stderr[-8000:]


def which(executable: str) -> str | None:
    return shutil.which(executable)


def _digest(path: str | None) -> str | None:
    if not path:
        return None
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def run_cli(
    argv: list[str],
    cwd: Path,
    env: dict[str, str],
    timeout: int,
    stdout_path: Path | None = None,
    stdin_path: Path | None = None,
    truncate: bool = True,
) -> CliResult:
    """Run an engine as an argv array. Never uses a shell; never interpolates strings."""
    started = time.monotonic()
    exe = shutil.which(argv[0], path=env.get("PATH")) if not os.path.isabs(argv[0]) else argv[0]
    if exe is None:
        raise EngineFailed(
            f"Engine executable '{argv[0]}' was not found.",
            hint="Install the engine (see `seqal doctor`) or run the pinned container.",
        )
    argv = [exe, *argv[1:]]
    cwd.mkdir(parents=True, exist_ok=True)

    stdin = open(stdin_path, "rb") if stdin_path else subprocess.DEVNULL
    out_fh = open(stdout_path, "wb") if stdout_path else subprocess.PIPE
    try:
        proc = subprocess.Popen(
            argv,
            cwd=str(cwd),
            env=env,
            stdin=stdin,
            stdout=out_fh,
            stderr=subprocess.PIPE,
            shell=False,
            start_new_session=True,
        )
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=15)
            except Exception:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except Exception:
                    pass
            raise EngineFailed(
                f"Engine exceeded the {timeout}s time limit and was stopped.",
                hint="Reduce the input size or ask an administrator for a longer runtime quota.",
            )
    finally:
        if stdin is not subprocess.DEVNULL:
            stdin.close()
        if out_fh is not subprocess.PIPE:
            out_fh.close()

    duration = time.monotonic() - started
    stdout_text = ""
    if out_fh is subprocess.PIPE:
        stdout_text = (out or b"").decode("utf-8", "replace")
        if truncate:
            stdout_text = stdout_text[:MAX_CAPTURE]
    stderr_text = (err or b"").decode("utf-8", "replace")
    if truncate:
        stderr_text = stderr_text[-MAX_CAPTURE:]

    result = CliResult(
        argv=argv,
        returncode=proc.returncode,
        stdout=stdout_text,
        stderr=stderr_text,
        duration_s=round(duration, 3),
        executable_path=exe,
        executable_sha256=_digest(exe),
    )
    if proc.returncode != 0:
        raise EngineFailed(
            f"Engine exited with status {proc.returncode}.",
            stderr_tail=result.stderr_tail,
            hint=_hint_for(proc.returncode, result.stderr_tail),
        )
    return result


def probe_version(argv: list[str], env: dict[str, str], timeout: int = 20) -> tuple[bool, str]:
    """Return (available, version text). Engines disagree about stdout vs stderr."""
    try:
        proc = subprocess.run(
            argv,
            env=env,
            capture_output=True,
            timeout=timeout,
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return False, ""
    text = (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    return True, first


def _hint_for(code: int, stderr: str) -> str:
    low = stderr.lower()
    if "no such file" in low or "not found" in low:
        return "A file expected by the engine is missing."
    if "memory" in low or "alloc" in low:
        return "The engine ran out of memory; shorten the input or raise the project quota."
    if code == 137:
        return "The process was killed (likely out of memory)."
    return "See the engine log tail for details."
