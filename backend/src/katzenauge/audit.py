"""The activity record. Never put secrets or investigation content in ``detail``."""

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select

from .db import AuditRow, Database, utcnow


class AuditLog:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def record(self, action: str, **detail: Any) -> None:
        async with self._db.session.begin() as session:
            session.add(AuditRow(action=action, detail=detail))

    async def recent(self, limit: int) -> list[AuditRow]:
        async with self._db.session() as session:
            query = select(AuditRow).order_by(AuditRow.id.desc()).limit(limit)
            return list((await session.scalars(query)).all())

    async def prune(self, days: int) -> None:
        async with self._db.session.begin() as session:
            cutoff = utcnow() - timedelta(days=days)
            await session.execute(delete(AuditRow).where(AuditRow.at < cutoff))
