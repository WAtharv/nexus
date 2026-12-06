from datetime import datetime, timezone
from typing import List, Optional

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field


class SaveItemRequest(BaseModel):
    recordId: str
    notes: Optional[str] = None
    tags: List[str] = Field(default_factory=list)


class UpdateSavedItemRequest(BaseModel):
    notes: Optional[str] = None
    tags: Optional[List[str]] = None


class SavedItemDoc(BaseModel):
    id: str = Field(default_factory=lambda: str(ObjectId()), alias="_id")
    userId: str
    recordId: str
    savedAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    notes: Optional[str] = None
    tags: List[str] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)
