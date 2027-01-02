import asyncio
import builtins
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import settings
from app.core.storage.base import StorageBackend, StorageNotFoundError, validate_key


class S3Storage(StorageBackend):
    def __init__(
        self,
        *,
        endpoint_url: str | None = None,
        region: str | None = None,
        bucket: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.bucket = bucket or settings.S3_BUCKET
        if not self.bucket:
            raise ValueError("S3_BUCKET must be configured for S3 storage.")
        endpoint_url = endpoint_url or settings.S3_ENDPOINT_URL or None
        region = region or settings.S3_REGION
        access_key_id = access_key_id or settings.S3_ACCESS_KEY_ID or None
        secret_access_key = secret_access_key or settings.S3_SECRET_ACCESS_KEY or None
        self._client = client or boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
            ),
        )

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self.bucket,
            Key=validate_key(key),
            Body=data,
            ContentType=content_type,
        )

    async def get(self, key: str) -> bytes:
        def read() -> bytes:
            try:
                response = self._client.get_object(
                    Bucket=self.bucket,
                    Key=validate_key(key),
                )
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") in {
                    "404",
                    "NoSuchKey",
                    "NotFound",
                }:
                    raise StorageNotFoundError("Stored object was not found.") from exc
                raise
            return response["Body"].read()

        return await asyncio.to_thread(read)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(
            self._client.delete_object,
            Bucket=self.bucket,
            Key=validate_key(key),
        )

    async def exists(self, key: str) -> bool:
        def check() -> bool:
            try:
                self._client.head_object(Bucket=self.bucket, Key=validate_key(key))
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") in {
                    "404",
                    "NoSuchKey",
                    "NotFound",
                }:
                    return False
                raise
            return True

        return await asyncio.to_thread(check)

    async def list(self, prefix: str) -> builtins.list[str]:
        safe_prefix = validate_key(prefix, allow_empty=True)

        def find() -> list[str]:
            paginator = self._client.get_paginator("list_objects_v2")
            return sorted(
                item["Key"]
                for page in paginator.paginate(Bucket=self.bucket, Prefix=safe_prefix)
                for item in page.get("Contents", [])
            )

        return await asyncio.to_thread(find)

    async def signed_url(
        self, key: str, expires_seconds: int, method: str = "GET"
    ) -> str:
        if method.upper() not in {"GET", "PUT"}:
            raise ValueError("S3 signed URLs support GET and PUT only.")
        if not 1 <= expires_seconds <= 604800:
            raise ValueError("Signed URL expiry must be between 1 and 604800 seconds.")
        client_method = "get_object" if method.upper() == "GET" else "put_object"
        return await asyncio.to_thread(
            self._client.generate_presigned_url,
            client_method,
            Params={"Bucket": self.bucket, "Key": validate_key(key)},
            ExpiresIn=expires_seconds,
            HttpMethod=method.upper(),
        )
