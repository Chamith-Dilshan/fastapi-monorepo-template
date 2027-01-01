import time
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest
from botocore.exceptions import ClientError

from app.core.storage.base import InvalidStorageKey, StorageNotFoundError, validate_key
from app.core.storage.local import LocalStorage
from app.core.storage.s3 import S3Storage


@pytest.mark.parametrize(
    "key", ["", "/absolute", "../secret", "a/../secret", "bad\x00key"]
)
def test_invalid_storage_keys_are_rejected(key):
    with pytest.raises(InvalidStorageKey):
        validate_key(key)


def test_storage_key_length_is_limited():
    with pytest.raises(InvalidStorageKey):
        validate_key("x" * 1025)


@pytest.mark.asyncio
async def test_local_storage_round_trip_list_and_delete(tmp_path):
    storage = LocalStorage(root=tmp_path, signing_key="test-signing-key")
    key = "users/123/report.pdf"

    await storage.put(key, b"report contents", "application/pdf")

    assert await storage.exists(key)
    assert await storage.get(key) == b"report contents"
    assert await storage.list("users/123/") == [key]
    assert await storage.list("") == [key]

    await storage.delete(key)
    assert not await storage.exists(key)
    assert await storage.list("") == []


@pytest.mark.asyncio
async def test_local_storage_missing_object_raises_storage_error(tmp_path):
    storage = LocalStorage(root=tmp_path, signing_key="test-signing-key")

    with pytest.raises(StorageNotFoundError, match="Stored object was not found"):
        await storage.get("missing.txt")


@pytest.mark.asyncio
async def test_local_signed_url_rejects_tampering_and_expiration(tmp_path):
    storage = LocalStorage(root=tmp_path, signing_key="test-signing-key")
    url = await storage.signed_url("users/123/report.pdf", 60)
    query = parse_qs(urlsplit(url).query)
    expires_at = int(query["expires"][0])
    signature = query["signature"][0]

    assert storage.verify_signed_url("users/123/report.pdf", expires_at, signature)
    assert not storage.verify_signed_url("users/123/report.pdf", expires_at, "invalid")
    assert not storage.verify_signed_url(
        "users/123/report.pdf", int(time.time()) - 1, signature
    )


@pytest.mark.asyncio
async def test_local_signed_url_rejects_invalid_expiry_and_method(tmp_path):
    storage = LocalStorage(root=tmp_path, signing_key="test-signing-key")

    with pytest.raises(ValueError, match="expiry"):
        await storage.signed_url("file.txt", 0)
    with pytest.raises(ValueError, match="GET"):
        await storage.signed_url("file.txt", 60, method="PUT")


@pytest.mark.asyncio
async def test_s3_storage_calls_are_offloaded_and_signed():
    client = Mock()
    body = Mock()
    body.read.return_value = b"s3 data"
    client.get_object.return_value = {"Body": body}
    client.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": "files/b.txt"}, {"Key": "files/a.txt"}]}
    ]
    client.generate_presigned_url.return_value = "https://s3.example/signed"
    storage = S3Storage(bucket="files", client=client)

    await storage.put("files/a.txt", b"s3 data", "text/plain")
    assert await storage.get("files/a.txt") == b"s3 data"
    await storage.delete("files/a.txt")
    assert await storage.exists("files/a.txt")
    assert await storage.list("files/") == ["files/a.txt", "files/b.txt"]
    assert await storage.signed_url("files/a.txt", 60) == "https://s3.example/signed"
    assert await storage.signed_url("files/a.txt", 60, method="PUT")

    client.put_object.assert_called_once_with(
        Bucket="files", Key="files/a.txt", Body=b"s3 data", ContentType="text/plain"
    )
    client.delete_object.assert_called_once_with(Bucket="files", Key="files/a.txt")
    assert client.generate_presigned_url.call_count == 2


@pytest.mark.asyncio
async def test_s3_storage_maps_missing_objects_and_propagates_other_errors():
    client = Mock()
    client_error = ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
    client.get_object.side_effect = client_error
    client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404"}}, "HeadObject"
    )
    storage = S3Storage(bucket="files", client=client)

    with pytest.raises(StorageNotFoundError):
        await storage.get("files/missing.txt")
    assert not await storage.exists("files/missing.txt")

    client.head_object.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied"}}, "HeadObject"
    )
    with pytest.raises(ClientError):
        await storage.exists("files/hidden.txt")


@pytest.mark.asyncio
async def test_s3_storage_validates_keys_and_signed_url_options():
    client = Mock()
    storage = S3Storage(bucket="files", client=client)

    with pytest.raises(InvalidStorageKey):
        await storage.put("../unsafe", b"data", "text/plain")
    with pytest.raises(ValueError, match="GET and PUT"):
        await storage.signed_url("files/key", 60, method="DELETE")
    with pytest.raises(ValueError, match="expiry"):
        await storage.signed_url("files/key", 604801)
    client.put_object.assert_not_called()
