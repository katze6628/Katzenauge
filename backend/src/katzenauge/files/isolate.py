"""Runs the file reader in a separate process with limits on memory, time and file size.

A damaged or hostile file can then at worst crash that process. The reader gets a copy of
nothing but the file, an empty environment and its own working folder.
"""

import asyncio
import json
import os
import resource
import sys
from pathlib import Path
from typing import Any

from ..net import SourceError

MEMORY = 2 * 1024**3
CPU_SECONDS = 240
WRITE_BYTES = 400 * 1024**2
_parallel = asyncio.Semaphore(2)


def _limits() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (WRITE_BYTES, WRITE_BYTES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


async def read_file(task: str, path: Path, out: Path, seconds: float = 300) -> dict[str, Any]:
    # The reader runs in its own folder, so relative paths would point somewhere else.
    path, out = path.resolve(), out.resolve()  # noqa: ASYNC240 - no waiting involved
    out.mkdir(parents=True, exist_ok=True, mode=0o700)  # noqa: ASYNC240 - one quick local call
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "HOME": str(out),
        "OMP_THREAD_LIMIT": "2",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    async with _parallel:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-m",
            "katzenauge.files.worker",
            task,
            str(path),
            str(out),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            stdin=asyncio.subprocess.DEVNULL,
            env=environment,
            cwd=out,
            preexec_fn=_limits,  # noqa: PLW1509
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), seconds)
        except TimeoutError:
            process.kill()
            await process.wait()
            raise SourceError("Reading the file took too long, so it was stopped.") from None
        except asyncio.CancelledError:
            process.kill()
            await process.wait()
            raise
    if process.returncode:
        reason = stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no details"]
        if (process.returncode or 0) < 0:
            raise SourceError("The file could not be read: it needed too much memory or time.")
        raise SourceError(f"The file could not be read ({reason[0][:200]}).")
    try:
        result: dict[str, Any] = json.loads(stdout)
    except ValueError as exc:
        raise SourceError("The file reader returned nothing usable.") from exc
    return result
