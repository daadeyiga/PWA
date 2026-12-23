import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Icon = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


class CategoryCreate(BaseModel):
    name: Name
    color: Color = "#2F5BFF"
    icon: Icon | None = None


class CategoryUpdate(BaseModel):
    name: Name | None = None
    color: Color | None = None
    icon: Icon | None = None


class ArchiveRequest(BaseModel):
    # where open tasks and habits go, needed if the category still has any
    reassign_to: uuid.UUID | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str
    icon: str | None
    archived_at: datetime | None
    open_tasks: int = Field(default=0)
