import builtins
from abc import ABC, abstractmethod


class StorageError(Exception):
    pass


class InvalidStorageKey(StorageError, ValueError):
    pass


class StorageNotFoundError(StorageError):
    pass


def validate_key(key: str, *, allow_empty: bool = False) -> str:
    if not isinstance(key, str):
        raise InvalidStorageKey("Storage key must be a string.")
    if (not key and not allow_empty) or key.startswith("/") or ".." in key:
        raise InvalidStorageKey("Storage key is invalid.")
    if "\x00" in key or len(key) > 1024:
        raise InvalidStorageKey("Storage key is invalid.")
    return key


class StorageBackend(ABC):
    @abstractmethod
    async def put(self, key: str, data: bytes, content_type: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def get(self, key: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    async def delete(self, key: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def exists(self, key: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def list(self, prefix: str) -> builtins.list[str]:
        raise NotImplementedError

    @abstractmethod
    async def signed_url(
        self, key: str, expires_seconds: int, method: str = "GET"
    ) -> str:
        raise NotImplementedError
