from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class StoredFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    content_type: str
    size: int
    sha256: str
    uploaded_by: UUID
    created_at: datetime


class FileURLResponse(BaseModel):
    url: str
    expires_at: datetime
