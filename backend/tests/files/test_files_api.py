import pytest

from app.core.config import settings
from app.models.user import UserRole

FILES = "/api/v1/files"


@pytest.mark.asyncio
async def test_file_upload_signed_download_and_soft_delete(
    client, make_user, auth_headers, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", tmp_path)
    user = await make_user()
    headers = await auth_headers(user)

    uploaded = await client.post(
        FILES,
        headers=headers,
        files={"file": ("report.pdf", b"pdf data", "application/pdf")},
    )

    assert uploaded.status_code == 201, uploaded.text
    body = uploaded.json()
    assert body["original_filename"] == "report.pdf"
    assert body["size"] == len(b"pdf data")
    file_id = body["id"]

    url_response = await client.get(f"{FILES}/{file_id}/url", headers=headers)
    assert url_response.status_code == 200
    signed_url = url_response.json()["url"]
    downloaded = await client.get(signed_url)
    assert downloaded.status_code == 200
    assert downloaded.content == b"pdf data"

    deleted = await client.delete(f"{FILES}/{file_id}", headers=headers)
    assert deleted.status_code == 204
    assert (
        await client.get(f"{FILES}/{file_id}/url", headers=headers)
    ).status_code == 404
    assert (await client.get(signed_url)).status_code == 404


@pytest.mark.asyncio
async def test_only_uploader_or_staff_can_access_a_file(
    client, make_user, auth_headers, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", tmp_path)
    owner = await make_user()
    other_user = await make_user()
    manager = await make_user(role=UserRole.MANAGER)
    uploaded = await client.post(
        FILES,
        headers=await auth_headers(owner),
        files={"file": ("report.pdf", b"pdf data", "application/pdf")},
    )
    file_id = uploaded.json()["id"]

    denied = await client.get(
        f"{FILES}/{file_id}/url", headers=await auth_headers(other_user)
    )
    allowed = await client.get(
        f"{FILES}/{file_id}/url", headers=await auth_headers(manager)
    )

    assert denied.status_code == 403
    assert allowed.status_code == 200


@pytest.mark.asyncio
async def test_upload_rejects_disallowed_content_type(
    client, make_user, auth_headers, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", tmp_path)
    user = await make_user()

    response = await client.post(
        FILES,
        headers=await auth_headers(user),
        files={"file": ("script.sh", b"echo unsafe", "text/x-shellscript")},
    )

    assert response.status_code == 415


@pytest.mark.asyncio
async def test_upload_rejects_files_over_the_configured_limit(
    client, make_user, auth_headers, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "STORAGE_LOCAL_PATH", tmp_path)
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    user = await make_user()

    response = await client.post(
        FILES,
        headers=await auth_headers(user),
        files={"file": ("large.pdf", b"x" * (1024 * 1024 + 1), "application/pdf")},
    )

    assert response.status_code == 413
