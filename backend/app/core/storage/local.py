import asyncio
import builtins
import hashlib
import hmac
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from app.core.config import settings
from app.core.storage.base import (
    InvalidStorageKey,
    StorageBackend,
    StorageNotFoundError,
    validate_key,
)


class LocalStorage(StorageBackend):
    def __init__(
        self,
        root: Path | str | None = None,
        signing_key: str | None = None,
    ) -> None:
        self.root = Path(root or settings.STORAGE_LOCAL_PATH).resolve()
        self._signing_key = signing_key or settings.SECRET_KEY

    def _path(self, key: str) -> Path:
        safe_key = validate_key(key)
        path = (self.root / Path(*safe_key.split("/"))).resolve()
        if not path.is_relative_to(self.root):
            raise InvalidStorageKey("Storage key is invalid.")
        return path

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        del content_type
        path = self._path(key)

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        await asyncio.to_thread(write)

    async def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError as exc:
            raise StorageNotFoundError("Stored object was not found.") from exc

    async def delete(self, key: str) -> None:
        path = self._path(key)
        await asyncio.to_thread(path.unlink, missing_ok=True)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).is_file)

    async def list(self, prefix: str) -> builtins.list[str]:
        safe_prefix = validate_key(prefix, allow_empty=True)

        def find() -> list[str]:
            if not self.root.exists():
                return []
            return sorted(
                path.relative_to(self.root).as_posix()
                for path in self.root.rglob("*")
                if path.is_file()
                and path.relative_to(self.root).as_posix().startswith(safe_prefix)
            )

        return await asyncio.to_thread(find)

    def _signature(self, key: str, expires_at: int, method: str) -> str:
        message = f"{method.upper()}\n{key}\n{expires_at}".encode()
        return hmac.new(
            self._signing_key.encode("utf-8"), message, hashlib.sha256
        ).hexdigest()

    def verify_signed_url(
        self,
        key: str,
        expires_at: int,
        signature: str,
        method: str = "GET",
    ) -> bool:
        try:
            validate_key(key)
        except InvalidStorageKey:
            return False
        if expires_at <= int(time.time()):
            return False
        expected = self._signature(key, expires_at, method)
        return hmac.compare_digest(expected, signature)

    async def signed_url(
        self, key: str, expires_seconds: int, method: str = "GET"
    ) -> str:
        safe_key = validate_key(key)
        if method.upper() != "GET":
            raise ValueError("Local storage supports signed GET URLs only.")
        if not 1 <= expires_seconds <= 604800:
            raise ValueError("Signed URL expiry must be between 1 and 604800 seconds.")
        expires_at = int(time.time()) + expires_seconds
        signature = self._signature(safe_key, expires_at, method)
        path = f"{settings.API_V1_PREFIX}/files/download/{quote(safe_key, safe='/')}"
        return f"{path}?{urlencode({'expires': expires_at, 'signature': signature})}"
