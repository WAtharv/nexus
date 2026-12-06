from datetime import datetime, timezone
from typing import Dict, List, Optional

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field

from app.models.record import LiteratureRecordDoc


class SearchRequest(BaseModel):
    channel_a: str = Field(min_length=1, max_length=300, description="Primary research/technology query term")
    channel_b: Optional[str] = Field(default=None, max_length=300, description="Optional secondary correlated term")
    channel_c: Optional[str] = Field(default=None, max_length=300, description="Optional tertiary refinement term")
    bypass_cache: bool = False
    rows_per_source: int = Field(default=25, ge=1, le=200)


class SearchRunDoc(BaseModel):
    id: str = Field(default_factory=lambda: str(ObjectId()), alias="_id")
    userId: str
    channel_a: str
    channel_b: Optional[str] = None
    channel_c: Optional[str] = None
    rowsPerSource: int = 25

    status: str = Field(default="pending")

    recordsPulled: int = 0
    passedGate: int = 0
    highConfidence: int = 0
    moderateConfidence: int = 0
    lowConfidence: int = 0
    relationHits: int = 0
    newsItems: int = 0
    originYear: Optional[int] = None
    latestYear: Optional[int] = None
    sweepTimeSeconds: float = 0.0
    # Per-source yield/latency, e.g. {"arXiv": {"latencyMs": 412, "yields": 9}}.
    sourceTelemetry: Dict[str, dict] = Field(default_factory=dict)

    isPinned: bool = False

    createdAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completedAt: Optional[datetime] = None

    model_config = ConfigDict(populate_by_name=True)


class SearchRunWithRecords(SearchRunDoc):
    cached: bool = False
    records: List[LiteratureRecordDoc] = Field(default_factory=list)
