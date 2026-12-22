"""User-changeable settings: their shape, limits and storage."""

from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .db import Database, SettingRow


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppearanceSettings(Section):
    theme: Literal["dark", "light", "system"] = "dark"


class AISettings(Section):
    base_url: str = "http://127.0.0.1:11434"
    model: str | None = Field(default=None, max_length=200)
    temperature: float = Field(default=0.2, ge=0, le=2)
    context_tokens: int = Field(default=8192, ge=2048, le=131072)
    timeout_seconds: int = Field(default=180, ge=10, le=1800)
    vision: Literal["auto", "on", "off"] = "auto"

    @field_validator("base_url")
    @classmethod
    def _plain_http_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError("Enter an address such as http://127.0.0.1:11434")
        if parts.username or parts.query or parts.fragment or parts.path not in {"", "/"}:
            raise ValueError("Enter only the server address and port")
        _ = parts.port  # raises ValueError when the port is out of range
        return value.rstrip("/")


class ResearchSettings(Section):
    """Default limits. Each investigation stores its own copy when it starts."""

    max_minutes: int = Field(default=30, ge=1, le=720)
    max_sources: int = Field(default=60, ge=1, le=1000)
    max_tasks: int = Field(default=80, ge=1, le=1000)
    max_depth: int = Field(default=3, ge=1, le=10)


class SourceSettings(Section):
    """Keys for outside services. The API never returns them (see ``PublicSettings``)."""

    abuseipdb_key: str | None = Field(default=None, min_length=10, max_length=200)
    certspotter_key: str | None = Field(default=None, min_length=10, max_length=200)
    brave_key: str | None = Field(default=None, min_length=10, max_length=200)
    #: Your own SearXNG server. It may be on this computer or in your network.
    searxng_url: str | None = Field(default=None, max_length=300)

    @field_validator("searxng_url")
    @classmethod
    def _search_address(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.query:
            raise ValueError("Enter the address of your SearXNG server, such as http://127.0.0.1:8888")
        _ = parts.port
        return value.rstrip("/")

    @field_validator("abuseipdb_key", "certspotter_key", "brave_key")
    @classmethod
    def _header_safe(cls, value: str | None) -> str | None:
        if value is not None and not (value.isascii() and value.isprintable() and " " not in value):
            raise ValueError("This does not look like a key")
        return value


class ExportSettings(Section):
    paper: Literal["A4", "Letter"] = "A4"
    include_source_text: bool = True


class PrivacySettings(Section):
    activity_retention_days: int = Field(default=90, ge=1, le=3650)


class LoggingSettings(Section):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class AppSettings(BaseModel):
    appearance: AppearanceSettings = Field(default_factory=AppearanceSettings)
    ai: AISettings = Field(default_factory=AISettings)
    research: ResearchSettings = Field(default_factory=ResearchSettings)
    sources: SourceSettings = Field(default_factory=SourceSettings)
    export: ExportSettings = Field(default_factory=ExportSettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)


class ConfiguredSources(BaseModel):
    abuseipdb_key: bool
    certspotter_key: bool
    brave_key: bool
    #: Not secret, so it is shown.
    searxng_url: str | None


class PublicSettings(BaseModel):
    """Settings as the interface sees them: keys are reduced to "is one saved?"."""

    appearance: AppearanceSettings
    ai: AISettings
    research: ResearchSettings
    sources: ConfiguredSources
    export: ExportSettings
    privacy: PrivacySettings
    logging: LoggingSettings

    @classmethod
    def of(cls, settings: AppSettings) -> "PublicSettings":
        values = settings.model_dump()
        values["sources"] = {
            name: value if name == "searxng_url" else bool(value) for name, value in values["sources"].items()
        }
        return cls.model_validate(values)


SECTIONS: dict[str, type[Section]] = {
    "appearance": AppearanceSettings,
    "ai": AISettings,
    "research": ResearchSettings,
    "sources": SourceSettings,
    "export": ExportSettings,
    "privacy": PrivacySettings,
    "logging": LoggingSettings,
}


class SettingsStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def load(self) -> AppSettings:
        async with self._db.session() as session:
            values = {}
            for name in SECTIONS:
                row = await session.get(SettingRow, name)
                if row is not None:
                    values[name] = row.value
        return AppSettings.model_validate(values)

    async def merged(self, section: str, changes: dict[str, Any]) -> Section:
        """Validate ``changes`` on top of the stored section, without saving."""
        current = getattr(await self.load(), section).model_dump()
        return SECTIONS[section].model_validate({**current, **changes})

    async def save(self, section: str, value: Section) -> None:
        async with self._db.write() as session:
            await session.merge(SettingRow(section=section, value=value.model_dump()))
