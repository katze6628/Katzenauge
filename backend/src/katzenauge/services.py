"""The long-lived objects shared by all requests."""

from dataclasses import dataclass

from .ai.service import AIService
from .audit import AuditLog
from .config import Config
from .db import Database
from .settings_store import SettingsStore


@dataclass
class Services:
    config: Config
    db: Database
    settings: SettingsStore
    audit: AuditLog
    ai: AIService

    @classmethod
    def create(cls, config: Config, ai: AIService | None = None) -> "Services":
        db = Database(config.database_path)
        return cls(
            config,
            db,
            SettingsStore(db),
            AuditLog(db),
            ai or AIService(config.allow_remote_ollama),
        )

    async def close(self) -> None:
        await self.ai.close()
        await self.db.close()
