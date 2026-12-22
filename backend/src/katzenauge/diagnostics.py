"""Checks of this computer, worded for people who are not technical."""

import asyncio
import os
import shutil
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text

from .ai.service import AIStatus
from .config import Config
from .db import Database
from .report import pdf
from .settings_store import SourceSettings

GIB = 1024**3


class Check(BaseModel):
    id: str
    label: str
    status: Literal["ok", "attention", "problem"]
    message: str
    fix: str | None = None


async def _output(*command: str) -> str | None:
    """Run a fixed command without a shell. Returns None when it fails."""
    try:
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
    except OSError:
        return None
    try:
        out, _ = await asyncio.wait_for(process.communicate(), 5)
    except TimeoutError:
        process.kill()
        await process.wait()
        return None
    return out.decode(errors="replace").strip() if process.returncode == 0 else None


async def _database(db: Database) -> Check:
    try:
        async with db.session() as session:
            result = await session.scalar(text("PRAGMA quick_check"))
    except Exception as exc:  # any failure here is the finding
        result = type(exc).__name__
    if result == "ok":
        return Check(id="database", label="Database", status="ok", message="Working normally.")
    return Check(
        id="database",
        label="Database",
        status="problem",
        message=f"The database check failed: {result}.",
        fix="Restore katzenauge.db from a backup.",
    )


def _disk(config: Config) -> Check:
    free = shutil.disk_usage(config.data_dir).free / GIB
    low = free < 5
    return Check(
        id="disk",
        label="Free disk space",
        status="attention" if low else "ok",
        message=f"{free:.0f} GB available.",
        fix="Free up some space before analysing large files." if low else None,
    )


async def _exiftool() -> Check:
    version = await _output("exiftool", "-ver")
    if version:
        return Check(
            id="exiftool",
            label="Photo details (ExifTool)",
            status="ok",
            message=f"Version {version} is installed.",
        )
    return Check(
        id="exiftool",
        label="Photo details (ExifTool)",
        status="attention",
        message="Not installed, so only common photo details are read.",
        fix="sudo apt install libimage-exiftool-perl",
    )


def _pdf() -> Check:
    reason = pdf.available()
    if reason is None:
        return Check(id="pdf", label="PDF reports", status="ok", message="Ready.")
    message, _, fix = reason.partition(" Run: ")
    return Check(id="pdf", label="PDF reports", status="attention", message=message, fix=fix or None)


async def _tesseract() -> Check:
    listing = await _output("tesseract", "--list-langs")
    label = "Text in images (Tesseract)"
    if listing is None:
        return Check(
            id="tesseract",
            label=label,
            status="attention",
            message="Not installed, so text in images and scanned PDFs is not read.",
            fix="sudo apt install tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu",
        )
    languages = [x for x in listing.splitlines()[1:] if x.strip() and x.strip() != "osd"]
    return Check(
        id="tesseract",
        label=label,
        status="ok",
        message=f"Installed with languages: {', '.join(languages[:8])}.",
    )


def graphics_check(sys_drm: Path = Path("/sys/class/drm"), kfd: Path = Path("/dev/kfd")) -> Check:
    """Find an AMD card through the kernel, without needing any ROCm tools."""
    label = "Graphics card"
    memory = []
    for vendor in sorted(sys_drm.glob("card[0-9]*/device/vendor")):
        try:
            if vendor.read_text().strip() == "0x1002":
                memory.append(int((vendor.parent / "mem_info_vram_total").read_text()) / GIB)
        except (OSError, ValueError):
            continue
    if not memory:
        return Check(
            id="gpu",
            label=label,
            status="attention",
            message="No AMD graphics card was found. AI still works, but more slowly.",
        )
    found = f"AMD card with {max(memory):.0f} GB of graphics memory."
    if not kfd.exists():
        return Check(
            id="gpu",
            label=label,
            status="attention",
            message=f"{found} Its compute driver is not active, so AI may be slow.",
            fix="Install the AMD driver described in Ollama's hardware guide.",
        )
    if not os.access(kfd, os.R_OK | os.W_OK):
        return Check(
            id="gpu",
            label=label,
            status="ok",
            message=f"{found} Your user account cannot use it directly, which only "
            "matters if you start Ollama yourself.",
        )
    return Check(id="gpu", label=label, status="ok", message=f"{found} Ready for AI work.")


def _ai(status: AIStatus) -> Check:
    level: Literal["ok", "attention"] = "ok" if status.state == "ready" else "attention"
    return Check(id="ai", label="Local AI", status=level, message=status.message)


def search_check(keys: SourceSettings) -> Check:
    label = "Web search"
    if keys.searxng_url:
        return Check(
            id="search", label=label, status="ok", message=f"Uses your SearXNG at {keys.searxng_url}."
        )
    if keys.brave_key:
        return Check(id="search", label=label, status="ok", message="Uses Brave Search with your key.")
    return Check(
        id="search",
        label=label,
        status="attention",
        message="Not set up, so web searches are not available.",
        fix="Add your SearXNG address or a Brave Search key under Settings, Outside services.",
    )


async def run_checks(
    config: Config, db: Database, ai: AIStatus, keys: SourceSettings | None = None
) -> list[Check]:
    database, exiftool, tesseract = await asyncio.gather(_database(db), _exiftool(), _tesseract())
    python = Check(
        id="python",
        label="Python",
        status="ok",
        message=f"Version {'.'.join(map(str, sys.version_info[:3]))}.",
    )
    return [
        _ai(ai),
        search_check(keys or SourceSettings()),
        graphics_check(),
        database,
        _disk(config),
        _pdf(),
        exiftool,
        tesseract,
        python,
    ]
