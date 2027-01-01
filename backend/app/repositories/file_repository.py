from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.stored_file import StoredFile


class FileRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, stored_file: StoredFile) -> StoredFile:
        self.db.add(stored_file)
        await self.db.flush()
        await self.db.refresh(stored_file)
        return stored_file

    async def get_by_id(self, file_id: UUID) -> StoredFile | None:
        result = await self.db.execute(
            select(StoredFile).where(StoredFile.id == file_id)
        )
        return result.scalar_one_or_none()

    async def get_by_key(self, key: str) -> StoredFile | None:
        result = await self.db.execute(select(StoredFile).where(StoredFile.key == key))
        return result.scalar_one_or_none()

    async def soft_delete(self, stored_file: StoredFile) -> None:
        stored_file.deleted_at = datetime.now(UTC)
        await self.db.flush()
