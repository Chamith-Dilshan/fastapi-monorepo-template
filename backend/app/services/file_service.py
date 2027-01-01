import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import (
    ForbiddenException,
    NotFoundException,
    ValidationException,
)
from app.core.storage.base import StorageBackend, StorageNotFoundError
from app.core.storage.factory import get_storage_backend
from app.core.storage.local import LocalStorage
from app.models.stored_file import StoredFile
from app.models.user import User, UserRole
from app.repositories.file_repository import FileRepository

_STAFF_ROLES = frozenset({UserRole.ADMIN, UserRole.MANAGER})


class FileService:
    def __init__(
        self,
        db: AsyncSession,
        storage: StorageBackend | None = None,
    ) -> None:
        self.repository = FileRepository(db)
        self.storage = storage or get_storage_backend()

    async def upload(
        self,
        uploader: User,
        *,
        filename: str,
        content_type: str,
        data: bytes,
    ) -> StoredFile:
        if not filename or len(filename) > 255:
            raise ValidationException(
                "A filename of at most 255 characters is required."
            )
        normalized_type = content_type.split(";", maxsplit=1)[0].strip().lower()
        if normalized_type not in settings.allowed_upload_content_types:
            raise ValidationException(
                "This file content type is not allowed.", status_code=415
            )
        if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
            raise ValidationException(
                "File exceeds the upload size limit.", status_code=413
            )

        file_id = uuid4()
        key = f"uploads/{uploader.id}/{file_id.hex}"
        await self.storage.put(key, data, normalized_type)
        return await self.repository.create(
            StoredFile(
                id=file_id,
                key=key,
                original_filename=filename,
                content_type=normalized_type,
                size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                uploaded_by=uploader.id,
            )
        )

    async def signed_url(self, actor: User, file_id: UUID) -> tuple[str, datetime]:
        stored_file = await self._get_live_file(file_id)
        self._authorize(actor, stored_file)
        expires_at = datetime.now(UTC) + timedelta(
            seconds=settings.STORAGE_SIGNED_URL_EXPIRE_SECONDS
        )
        url = await self.storage.signed_url(
            stored_file.key, settings.STORAGE_SIGNED_URL_EXPIRE_SECONDS
        )
        return url, expires_at

    async def soft_delete(self, actor: User, file_id: UUID) -> None:
        stored_file = await self._get_live_file(file_id)
        self._authorize(actor, stored_file)
        await self.repository.soft_delete(stored_file)

    async def download_signed(
        self,
        key: str,
        *,
        expires_at: int,
        signature: str,
    ) -> tuple[StoredFile, bytes]:
        if not isinstance(
            self.storage, LocalStorage
        ) or not self.storage.verify_signed_url(key, expires_at, signature):
            raise ForbiddenException("Invalid or expired signed URL.")
        stored_file = await self.repository.get_by_key(key)
        if stored_file is None or stored_file.deleted_at is not None:
            raise NotFoundException("File not found.")
        try:
            data = await self.storage.get(key)
        except StorageNotFoundError as exc:
            raise NotFoundException("File not found.") from exc
        return stored_file, data

    async def _get_live_file(self, file_id: UUID) -> StoredFile:
        stored_file = await self.repository.get_by_id(file_id)
        if stored_file is None or stored_file.deleted_at is not None:
            raise NotFoundException("File not found.")
        return stored_file

    @staticmethod
    def _authorize(actor: User, stored_file: StoredFile) -> None:
        if actor.id != stored_file.uploaded_by and actor.role not in _STAFF_ROLES:
            raise ForbiddenException("You do not have access to this file.")
