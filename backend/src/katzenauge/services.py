"""The long-lived objects shared by all requests."""

from dataclasses import dataclass

from .ai.service import AIService
from .audit import AuditLog
from .config import Config
from .db import Database
from .files.store import FileStore
from .net import DnsClient, GuardedClient
from .research.engine import Engine
from .research.evaluator import Evaluator
from .settings_store import SettingsStore


@dataclass
class Services:
    config: Config
    db: Database
    settings: SettingsStore
    audit: AuditLog
    ai: AIService
    http: GuardedClient
    dns: DnsClient
    engine: Engine
    files: FileStore

    @classmethod
    def create(
        cls,
        config: Config,
        ai: AIService | None = None,
        http: GuardedClient | None = None,
        dns: DnsClient | None = None,
    ) -> "Services":
        db = Database(config.database_path)
        settings, audit = SettingsStore(db), AuditLog(db)
        http, dns = http or GuardedClient(), dns or DnsClient()
        ai = ai or AIService(config.allow_remote_ollama)
        files = FileStore(db, config.data_dir / "files")
        return cls(
            config=config,
            db=db,
            settings=settings,
            audit=audit,
            http=http,
            dns=dns,
            ai=ai,
            engine=Engine(db, settings, audit, http, dns, Evaluator(db, settings, ai, files), files),
            files=files,
        )

    async def close(self) -> None:
        await self.engine.close()
        await self.http.close()
        await self.ai.close()
        await self.db.close()
