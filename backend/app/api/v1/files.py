from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Query, Response, UploadFile, status

from app.core.config import settings
from app.dependencies.database_dep import SessionDep
from app.dependencies.security_dep import CurrentUser
from app.dtos.file_dto import FileURLResponse, StoredFileResponse
from app.services.file_service import FileService

router = APIRouter(
    tags=["Files"],
    prefix=f"{settings.API_V1_PREFIX}/files",
)


@router.post("", response_model=StoredFileResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    db: SessionDep,
    current_user: CurrentUser,
    file: Annotated[UploadFile, File()],
) -> StoredFileResponse:
    try:
        data = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
        stored_file = await FileService(db).upload(
            current_user,
            filename=file.filename or "",
            content_type=file.content_type or "",
            data=data,
        )
        return StoredFileResponse.model_validate(stored_file)
    finally:
        await file.close()


@router.get("/download/{key:path}", include_in_schema=False)
async def download_file(
    key: str,
    db: SessionDep,
    expires: Annotated[int, Query(gt=0)],
    signature: Annotated[str, Query(min_length=1)],
) -> Response:
    stored_file, data = await FileService(db).download_signed(
        key, expires_at=expires, signature=signature
    )
    filename = quote(stored_file.original_filename, safe="")
    return Response(
        content=data,
        media_type=stored_file.content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{file_id}/url", response_model=FileURLResponse)
async def get_file_url(
    file_id: UUID,
    db: SessionDep,
    current_user: CurrentUser,
) -> FileURLResponse:
    url, expires_at = await FileService(db).signed_url(current_user, file_id)
    return FileURLResponse(url=url, expires_at=expires_at)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    file_id: UUID,
    db: SessionDep,
    current_user: CurrentUser,
) -> Response:
    await FileService(db).soft_delete(current_user, file_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
