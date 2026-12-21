"""Turns a report into a PDF file."""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from ..settings_store import ExportSettings
from .build import Report

HERE = Path(__file__).parent
FONT = (HERE / "font.woff2").as_uri()

_templates = Environment(
    loader=FileSystemLoader(HERE),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


class PdfUnavailable(Exception):
    pass


def _weasyprint() -> Any:
    try:
        import weasyprint  # type: ignore[import-untyped]
    except OSError as exc:  # the Python package is there, but a system library is not
        raise PdfUnavailable(
            "A system library for PDF files is missing. Run: sudo apt install libpango-1.0-0 "
            "libpangoft2-1.0-0 libharfbuzz-subset0"
        ) from exc
    return weasyprint


def available() -> str | None:
    """Returns the reason if PDF files cannot be made."""
    try:
        _weasyprint()
    except PdfUnavailable as exc:
        return str(exc)
    return None


def render_html(report: Report, options: ExportSettings) -> str:
    return _templates.get_template("report.html").render(r=report, o=options, font=FONT)


def create_pdf(report: Report, options: ExportSettings) -> bytes:
    weasyprint = _weasyprint()

    class FontOnly(weasyprint.urls.URLFetcher):  # type: ignore[misc, name-defined]
        """The report must not load anything, except its own font."""

        def fetch(self, url: str, headers: Any = None) -> Any:
            if url != FONT:
                raise ValueError("The report does not load outside content.")
            return super().fetch(url, headers)

    document = weasyprint.HTML(
        string=render_html(report, options), url_fetcher=FontOnly(allowed_protocols=["file"])
    )
    result: bytes = document.write_pdf()
    return result
