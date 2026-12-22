"""Keeps uploaded files and what was derived from them.

Files are stored under their SHA-256 hash, so the name a user gave never becomes part of a path.
"""

import hashlib
import re
import shutil
import uuid
import zipfile
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import delete, select

from ..db import Database, utcnow
from ..models import StoredFile, Task, investigation_files

MAX_BYTES = 100 * 1024 * 1024
Kind = Literal["document", "image"]

#: (start of the file, format name, kind, shown by the browser as it is)
SIGNATURES: list[tuple[bytes, str, Kind, str | None]] = [
    (b"%PDF-", "PDF", "document", None),
    (b"\xff\xd8\xff", "JPEG", "image", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "PNG", "image", "image/png"),
    (b"GIF87a", "GIF", "image", "image/gif"),
    (b"GIF89a", "GIF", "image", "image/gif"),
    (b"II*\x00", "TIFF", "image", None),
    (b"MM\x00*", "TIFF", "image", None),
    (b"BM", "BMP", "image", None),
]
SUPPORTED = "PDF, Word (.docx), text, HTML, JPEG, PNG, GIF, WebP, TIFF and BMP"


class Unsupported(Exception):
    pass


class TooLarge(Exception):
    pass


class FileOut(BaseModel):
    id: str
    name: str
    kind: Kind
    format: str
    size: int
    sha256: str
    #: Pictures the interface can show: original, preview, ela
    views: list[str]


def clean_name(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return name[:200] or "unnamed"


def identify(path: Path) -> tuple[str, Kind, str | None]:
    with path.open("rb") as handle:
        head = handle.read(8192)
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WebP", "image", "image/webp"
    for start, name, kind, browser in SIGNATURES:
        if head.startswith(start):
            return name, kind, browser
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as archive:
                if "word/document.xml" in archive.namelist():
                    return "Word", "document", None
        except zipfile.BadZipFile:
            pass
        raise Unsupported(f"This archive is not a Word document. Supported: {SUPPORTED}.")
    if b"\x00" not in head:
        text = head.decode("utf-8", errors="ignore").lstrip().lower()
        if text.startswith(("<!doctype html", "<html")):
            return "HTML", "document", None
        return "Text", "document", None
    raise Unsupported(f"This file type is not supported. Supported: {SUPPORTED}.")


class FileStore:
    def __init__(self, db: Database, folder: Path) -> None:
        self._db, self.folder = db, folder

    def path(self, sha256: str, suffix: str = "") -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise ValueError("not a hash")
        return self.folder / f"{sha256}{suffix}"

    def derived(self, sha256: str) -> Path:
        """A folder for what the reader makes from a file."""
        return self.path(sha256, ".d")

    async def save(self, chunks: AsyncIterator[bytes], name: str) -> StoredFile:
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.folder / f"upload-{uuid.uuid4().hex}"
        digest, size = hashlib.sha256(), 0
        try:
            with temporary.open("xb") as handle:
                temporary.chmod(0o600)
                async for chunk in chunks:
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise TooLarge(f"Files can be at most {MAX_BYTES // 1024 // 1024} MB.")
                    digest.update(chunk)
                    handle.write(chunk)
            if size == 0:
                raise Unsupported("The file is empty.")
            kind_name, kind, _ = identify(temporary)
            sha = digest.hexdigest()
            target = self.path(sha)
            if target.exists():
                temporary.unlink()
            else:
                temporary.rename(target)
        finally:
            temporary.unlink(missing_ok=True)
        async with self._db.write() as session:
            row = StoredFile(
                id=uuid.uuid4().hex,
                sha256=sha,
                name=clean_name(name),
                size=size,
                kind=kind,
                format=kind_name,
            )
            session.add(row)
        return row

    async def get(self, identifier: str) -> StoredFile | None:
        async with self._db.session() as session:
            return await session.get(StoredFile, identifier)

    def text(self, row: StoredFile) -> str:
        path = self.derived(row.sha256) / "text.txt"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def describe(self, row: StoredFile) -> FileOut:
        folder = self.derived(row.sha256)
        views = [
            view
            for view, present in (
                ("original", row.kind == "image" and identify(self.path(row.sha256))[2] is not None),
                ("preview", (folder / "preview.png").exists()),
                ("ela", (folder / "ela.png").exists()),
            )
            if present
        ]
        return FileOut(
            id=row.id,
            name=row.name,
            kind=row.kind,
            format=row.format,
            size=row.size,
            sha256=row.sha256,
            views=views,
        )

    def page_path(self, url: str) -> Path:
        """Where the text of a web page is kept, for comparing pages."""
        return self.folder.parent / "pages" / f"{hashlib.sha256(url.encode()).hexdigest()}.txt"

    def save_page(self, url: str, text: str) -> None:
        path = self.page_path(url)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o600)

    def page_text(self, url: str) -> str:
        path = self.page_path(url)
        return path.read_text(encoding="utf-8") if path.exists() else ""

    async def prune_pages(self) -> None:
        """Remove saved page texts that no investigation refers to any more."""
        folder = self.folder.parent / "pages"
        if not folder.exists():
            return
        async with self._db.session() as session:
            urls = set(await session.scalars(select(Task.target).where(Task.target_type == "page")))
        keep = {self.page_path(url).name for url in urls}
        for path in folder.iterdir():
            if path.name not in keep:
                path.unlink(missing_ok=True)

    async def release(self, identifiers: list[str]) -> None:
        """Remove these files if no investigation uses them any more."""
        await self._remove(StoredFile.id.in_(identifiers))

    async def prune(self, older_than: timedelta = timedelta(days=1)) -> None:
        """Remove files that belong to no investigation, such as uploads of an abandoned wizard."""
        await self._remove(StoredFile.created_at < utcnow() - older_than)

    async def _remove(self, condition: Any) -> None:
        linked = select(investigation_files.c.file_id)
        async with self._db.write() as session:
            rows = list(
                await session.scalars(select(StoredFile).where(StoredFile.id.not_in(linked), condition))
            )
            await session.execute(delete(StoredFile).where(StoredFile.id.in_([r.id for r in rows])))
            remaining = set(await session.scalars(select(StoredFile.sha256)))
        for sha in {r.sha256 for r in rows} - remaining:
            self.path(sha).unlink(missing_ok=True)
            shutil.rmtree(self.derived(sha), ignore_errors=True)
