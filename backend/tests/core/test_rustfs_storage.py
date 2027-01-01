import os
from uuid import uuid4

import boto3
import httpx
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.storage.s3 import S3Storage


@pytest.fixture
def rustfs_storage() -> S3Storage:
    endpoint_url = os.getenv("S3_TEST_ENDPOINT_URL")
    if not endpoint_url:
        pytest.skip("S3_TEST_ENDPOINT_URL is not configured")

    access_key = os.getenv("S3_TEST_ACCESS_KEY_ID", "rustfs-test-access")
    secret_key = os.getenv("S3_TEST_SECRET_ACCESS_KEY", "rustfs-test-secret")
    bucket = os.getenv("S3_TEST_BUCKET", "template-storage-tests")
    client = boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        region_name="us-east-1",
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )
    try:
        client.create_bucket(Bucket=bucket)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") not in {
            "BucketAlreadyExists",
            "BucketAlreadyOwnedByYou",
        }:
            raise
    return S3Storage(
        endpoint_url=endpoint_url,
        region="us-east-1",
        bucket=bucket,
        access_key_id=access_key,
        secret_access_key=secret_key,
        client=client,
    )


@pytest.mark.rustfs
@pytest.mark.asyncio
async def test_rustfs_storage_round_trip_list_signed_url_and_delete(rustfs_storage):
    storage = rustfs_storage
    key = f"integration/{uuid4().hex}.txt"
    contents = b"RustFS storage integration"

    await storage.put(key, contents, "text/plain")
    assert await storage.exists(key)
    assert await storage.get(key) == contents
    assert key in await storage.list("integration/")

    signed_url = await storage.signed_url(key, 60)
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(signed_url)
    assert response.status_code == 200
    assert response.content == contents

    await storage.delete(key)
    assert not await storage.exists(key)
