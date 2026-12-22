"""Start-up configuration, read from KATZENAUGE_* environment variables.

Anything a user may change while the app runs lives in ``settings_store`` instead.
"""

import os
from ipaddress import ip_address
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "katzenauge"


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KATZENAUGE_")

    host: str = "127.0.0.1"
    port: int = Field(default=8420, ge=1024, le=65535)
    data_dir: Path = Field(default_factory=_default_data_dir)
    allow_remote_ollama: bool = False

    @field_validator("host")
    @classmethod
    def _loopback_only(cls, value: str) -> str:
        # There is no login, so listening on another interface would expose everything.
        if value != "localhost" and not ip_address(value).is_loopback:
            raise ValueError("Katzenauge only listens on this computer (127.0.0.1, ::1, localhost)")
        return value

    @field_validator("data_dir")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        return value.expanduser().resolve()

    @property
    def database_path(self) -> Path:
        return self.data_dir / "katzenauge.db"

    @property
    def log_path(self) -> Path:
        return self.data_dir / "logs" / "katzenauge.log"

    def prepare_directories(self) -> None:
        """Create the data folders, readable by their owner only."""
        for folder in (self.data_dir, self.log_path.parent):
            folder.mkdir(parents=True, exist_ok=True)
            folder.chmod(0o700)
