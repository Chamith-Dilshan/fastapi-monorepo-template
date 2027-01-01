from app.core.config import settings
from app.core.storage.base import StorageBackend
from app.core.storage.local import LocalStorage
from app.core.storage.s3 import S3Storage


def get_storage_backend() -> StorageBackend:
    if settings.STORAGE_PROVIDER == "local":
        return LocalStorage()
    return S3Storage()
