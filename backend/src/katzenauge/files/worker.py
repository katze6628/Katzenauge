"""The file reader. Runs in its own limited process (see isolate.py) and prints JSON.

python -I -m katzenauge.files.worker document|image <file> <output folder>
"""

import io
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

MAX_TEXT = 2_000_000
MAX_OCR_PAGES = 40
OCR_LANGUAGES = ("eng", "deu", "fra", "spa", "ita", "nld", "por")
#: Fields that would only reveal the internal storage path or this computer.
HIDDEN = re.compile(r"^File:(Directory|FileName|FilePermissions|File(Access|Inode|Modify)Date)$|^ExifTool:")


def _run(command: list[str], data: bytes | None = None, timeout: int = 120) -> bytes | None:
    try:
        done = subprocess.run(  # noqa: S603 - fixed programs, no shell
            command, input=data, capture_output=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _languages() -> str:
    listing = _run(["tesseract", "--list-langs"], timeout=20)
    known = set(listing.decode(errors="replace").split()) if listing else set()
    return "+".join(code for code in OCR_LANGUAGES if code in known) or "eng"


def ocr(image: bytes, languages: str) -> str:
    if shutil.which("tesseract") is None:
        return ""
    text = _run(["tesseract", "stdin", "stdout", "-l", languages, "--psm", "3"], image)
    return text.decode("utf-8", errors="replace").strip() if text else ""


def _pdf_date(value: Any) -> str | None:
    match = re.match(r"D?:?(\d{4})(\d{2})?(\d{2})?", str(value or ""))
    if not match:
        return None
    try:
        return datetime(int(match[1]), int(match[2] or 1), int(match[3] or 1)).date().isoformat()
    except ValueError:
        return None


def read_pdf(path: Path, notes: list[str]) -> tuple[str, dict[str, Any]]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        notes.append("The PDF is protected by a password, so its text could not be read.")
        return "", {"pages": len(reader.pages)}
    meta: Any = reader.metadata or {}
    info = {
        "pages": len(reader.pages),
        "title": meta.get("/Title"),
        "author": meta.get("/Author"),
        "created_with": meta.get("/Creator"),
        "converted_by": meta.get("/Producer"),
        "created": _pdf_date(meta.get("/CreationDate")),
        "modified": _pdf_date(meta.get("/ModDate")),
    }
    parts, scanned, languages = [], 0, None
    for page in reader.pages[:2000]:
        text = page.extract_text() or ""
        if len(text.strip()) < 20 and scanned < MAX_OCR_PAGES:
            try:
                images = list(page.images)
            except Exception:  # noqa: BLE001 - a broken image only loses that page's text
                images = []
            if images:
                languages = languages or _languages()
                text = "\n".join(ocr(picture.data or b"", languages) for picture in images[:4])
                scanned += 1
        parts.append(text)
        if sum(map(len, parts)) > MAX_TEXT:
            notes.append("Only the beginning of the document was read, because it is very long.")
            break
    if scanned:
        info["scanned_pages"] = scanned
        notes.append(
            f"{scanned} pages are scans. Their text was recognized automatically and may contain errors."
        )
    return "\n\n".join(parts), info


def read_docx(path: Path) -> tuple[str, dict[str, Any]]:
    import docx

    document = docx.Document(str(path))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    core = document.core_properties
    info = {
        "title": core.title or None,
        "author": core.author or None,
        "last_saved_by": core.last_modified_by or None,
        "created": core.created.date().isoformat() if core.created else None,
        "modified": core.modified.date().isoformat() if core.modified else None,
    }
    return "\n".join(parts), info


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self._skip += tag in {"script", "style", "noscript", "template"}
        self._in_title |= tag == "title"
        if tag in {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        self._skip -= tag in {"script", "style", "noscript", "template"} and self._skip > 0
        self._in_title &= tag != "title"

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def document(path: Path, out: Path) -> dict[str, Any]:
    head = path.read_bytes()[:8]
    notes: list[str] = []
    if head.startswith(b"%PDF-"):
        text, info = read_pdf(path, notes)
    elif head.startswith(b"PK"):
        text, info = read_docx(path)
    else:
        raw = _decode(path.read_bytes()[: MAX_TEXT * 2])
        if raw.lstrip().lower().startswith(("<!doctype html", "<html")):
            parser = _Text()
            parser.feed(raw)
            text, info = "".join(parser.parts), {"title": parser.title.strip() or None}
        else:
            text, info = raw, {}
    text = re.sub(r"[ \t]+", " ", text)[:MAX_TEXT]
    (out / "text.txt").write_text(text, encoding="utf-8")
    return {"info": {k: str(v)[:300] for k, v in info.items() if v not in (None, "")}, "notes": notes}


def exiftool(path: Path) -> dict[str, str] | None:
    data = _run(["exiftool", "-json", "-G0", "-c", "%+.6f", "--", str(path)])
    if data is None:
        return None
    try:
        values = json.loads(data)[0]
    except (ValueError, IndexError):
        return None
    return {
        key: str(value)[:500]
        for key, value in values.items()
        if ":" in key and not HIDDEN.match(key) and "Binary data" not in str(value)
    }


def _pillow_metadata(image: Any) -> dict[str, str]:
    from PIL import ExifTags, IptcImagePlugin

    result: dict[str, str] = {}
    exif = image.getexif()
    sections = [(dict(exif), ExifTags.TAGS), (exif.get_ifd(ExifTags.IFD.Exif), ExifTags.TAGS)]
    for values, names in sections:
        for tag, value in values.items():
            if tag in (ExifTags.IFD.Exif, ExifTags.IFD.GPSInfo) or isinstance(value, bytes):
                continue
            result[f"EXIF:{names.get(tag, tag)}"] = str(value)[:500]
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)

    def degrees(value: Any, reference: Any, negative: str) -> float | None:
        try:
            number = float(value[0]) + float(value[1]) / 60 + float(value[2]) / 3600
        except (TypeError, IndexError, ValueError, ZeroDivisionError):
            return None
        return -number if str(reference).upper().startswith(negative) else number

    latitude, longitude = degrees(gps.get(2), gps.get(1), "S"), degrees(gps.get(4), gps.get(3), "W")
    if latitude is not None and longitude is not None:
        result["Composite:GPSLatitude"] = f"{latitude:+.6f}"
        result["Composite:GPSLongitude"] = f"{longitude:+.6f}"
    iptc = IptcImagePlugin.getiptcinfo(image) or {}
    for (_, number), label in {
        (2, 80): "By-line",
        (2, 116): "CopyrightNotice",
        (2, 120): "Caption-Abstract",
        (2, 25): "Keywords",
        (2, 90): "City",
        (2, 101): "Country-PrimaryLocationName",
        (2, 105): "Headline",
    }.items():
        value = iptc.get((2, number))
        if value:
            items = value if isinstance(value, list) else [value]
            result[f"IPTC:{label}"] = ", ".join(_decode(v) for v in items)[:500]
    return result


def _gray(image: Any, size: tuple[int, int]) -> list[int]:
    return list(image.convert("L").resize(size).getdata())


def image(path: Path, out: Path) -> dict[str, Any]:
    from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

    Image.MAX_IMAGE_PIXELS = 120_000_000
    notes: list[str] = []
    picture = Image.open(path)
    picture.load()
    metadata = exiftool(path)
    if metadata is None:
        metadata = _pillow_metadata(picture)
        notes.append("ExifTool is not installed, so only common metadata was read.")
    upright = ImageOps.exif_transpose(picture).convert("RGB")
    upright.thumbnail((1600, 1600))
    upright.save(out / "preview.png")
    small = upright.copy()
    small.thumbnail((1024, 1024))
    small.save(out / "ai.jpg", quality=88)
    stats = ImageStat.Stat(upright.convert("L"))
    edges = ImageStat.Stat(upright.convert("L").filter(ImageFilter.FIND_EDGES))
    result: dict[str, Any] = {
        "format": picture.format,
        "width": picture.width,
        "height": picture.height,
        "metadata": metadata,
        "notes": notes,
        "brightness": round(stats.mean[0]),
        "edge_strength": round(edges.mean[0], 1),
    }
    if picture.format == "JPEG":
        buffer = io.BytesIO()
        original = picture.convert("RGB")
        original.save(buffer, "JPEG", quality=90)
        difference = ImageChops.difference(original, Image.open(buffer).convert("RGB"))
        extrema = max(int(band[1]) for band in difference.getextrema()) or 1  # type: ignore[index]
        difference = difference.point(lambda value: min(255, value * 255 // extrema))
        difference.thumbnail((1600, 1600))
        difference.save(out / "ela.png")
        result["ela_mean"] = round(sum(ImageStat.Stat(difference).mean) / 3, 1)
        thumbnail = _run(["exiftool", "-b", "-ThumbnailImage", "--", str(path)])
        if thumbnail:
            try:
                embedded = Image.open(io.BytesIO(thumbnail))
                ratio_main = picture.width / picture.height
                ratio_thumb = embedded.width / embedded.height
                if abs(ratio_main - ratio_thumb) < 0.05:
                    a, b = _gray(picture, (32, 32)), _gray(embedded, (32, 32))
                    result["thumbnail_difference"] = round(
                        sum(abs(x - y) for x, y in zip(a, b, strict=True)) / 1024, 1
                    )
                else:
                    result["thumbnail_difference"] = None
                    result["thumbnail_shape_differs"] = True
            except Exception:  # noqa: BLE001 - an unreadable thumbnail is simply not compared
                result["thumbnail_difference"] = None
    text = ocr((out / "preview.png").read_bytes(), _languages())
    (out / "text.txt").write_text(text[:MAX_TEXT], encoding="utf-8")
    return result


def main() -> None:
    task, path, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    result = document(path, out) if task == "document" else image(path, out)
    sys.stdout.write(json.dumps(result, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
