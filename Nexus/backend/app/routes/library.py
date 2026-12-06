from typing import List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from pymongo import DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.database import get_db
from app.models.library import SavedItemDoc, SaveItemRequest, UpdateSavedItemRequest
from app.models.user import UserInDB
from app.routes.auth import get_current_user

router = APIRouter(prefix="/library", tags=["library"])


class ToggleLibraryRequest(BaseModel):
    recordId: str
    notes: Optional[str] = None
    tags: List[str] = Field(default_factory=list)


class ToggleLibraryResponse(BaseModel):
    recordId: str
    saved: bool
    item: Optional[SavedItemDoc] = None


async def _assert_record_owned_by_user(db, record_id: str, user_id: str) -> None:
    try:
        object_id = ObjectId(record_id)
    except InvalidId:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")

    record = await db.literature_records.find_one({"_id": object_id})
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")

    parent_run = await db.search_runs.find_one({"_id": ObjectId(record["runId"]), "userId": user_id})
    if parent_run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")


@router.get("", response_model=List[SavedItemDoc])
async def list_saved_items(current_user: UserInDB = Depends(get_current_user)) -> List[SavedItemDoc]:
    db = get_db()
    cursor = db.saved_library.find({"userId": current_user.id}).sort("savedAt", DESCENDING)
    items = []
    async for raw_item in cursor:
        raw_item["_id"] = str(raw_item["_id"])
        items.append(SavedItemDoc(**raw_item))
    return items


@router.post("", response_model=SavedItemDoc, status_code=status.HTTP_201_CREATED)
async def save_item(
    payload: SaveItemRequest, current_user: UserInDB = Depends(get_current_user)
) -> SavedItemDoc:
    db = get_db()
    await _assert_record_owned_by_user(db, payload.recordId, current_user.id)

    item = SavedItemDoc(
        userId=current_user.id, recordId=payload.recordId, notes=payload.notes, tags=payload.tags
    )
    document = item.model_dump(by_alias=True)
    document["_id"] = ObjectId(item.id)
    try:
        await db.saved_library.insert_one(document)
    except DuplicateKeyError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Record already saved")
    return item


@router.post("/toggle", response_model=ToggleLibraryResponse)
async def toggle_library_item(
    payload: ToggleLibraryRequest, current_user: UserInDB = Depends(get_current_user)
) -> ToggleLibraryResponse:
    """Saves the record if it isn't already in the user's library, or removes
    it if it is - a single idempotent-per-click endpoint for a save/unsave
    toggle button, instead of the caller having to track state itself."""
    db = get_db()

    existing = await db.saved_library.find_one(
        {"userId": current_user.id, "recordId": payload.recordId}
    )
    if existing is not None:
        await db.saved_library.delete_one({"_id": existing["_id"]})
        return ToggleLibraryResponse(recordId=payload.recordId, saved=False, item=None)

    await _assert_record_owned_by_user(db, payload.recordId, current_user.id)
    item = SavedItemDoc(
        userId=current_user.id, recordId=payload.recordId, notes=payload.notes, tags=payload.tags
    )
    document = item.model_dump(by_alias=True)
    document["_id"] = ObjectId(item.id)
    try:
        await db.saved_library.insert_one(document)
    except DuplicateKeyError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Record already saved")
    return ToggleLibraryResponse(recordId=payload.recordId, saved=True, item=item)


@router.patch("/{record_id}", response_model=SavedItemDoc)
async def update_saved_item(
    record_id: str,
    payload: UpdateSavedItemRequest,
    current_user: UserInDB = Depends(get_current_user),
) -> SavedItemDoc:
    db = get_db()
    update_fields = payload.model_dump(exclude_unset=True)
    if not update_fields:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields to update")

    updated = await db.saved_library.find_one_and_update(
        {"userId": current_user.id, "recordId": record_id},
        {"$set": update_fields},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved item not found")
    updated["_id"] = str(updated["_id"])
    return SavedItemDoc(**updated)


@router.delete("/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unsave_item(record_id: str, current_user: UserInDB = Depends(get_current_user)) -> None:
    db = get_db()
    result = await db.saved_library.delete_one({"userId": current_user.id, "recordId": record_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved item not found")
