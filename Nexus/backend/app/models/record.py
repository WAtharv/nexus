from datetime import datetime, timezone
from typing import List, Literal, Optional

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field

DocType = Literal["PAPER", "PATENT", "REVIEW", "NEWS"]
ConfidenceTier = Literal["HIGH", "MODERATE", "LOW"]
# "No textual overlap" is a real outcome the NLP engine reports (metadata-only
# match, no literal co-occurrence) - kept alongside the four spec'd evidence
# types rather than dropped, since excluding it would reject valid records.
EvidenceType = Literal[
    "Same sentence", "Adjacent sentences", "Same document", "Direct match", "No textual overlap"
]


class PatentMetadata(BaseModel):
    patentNumber: Optional[str] = None
    assignee: Optional[str] = None
    priorityYear: Optional[int] = None
    jurisdiction: Optional[str] = None


class NewsMetadata(BaseModel):
    publisher: Optional[str] = None
    publishedDate: Optional[str] = None
    summarySnippet: Optional[str] = None


class LiteratureRecordDoc(BaseModel):
    id: str = Field(default_factory=lambda: str(ObjectId()), alias="_id")
    runId: str
    docType: DocType = "PAPER"

    title: str
    authors: List[str] = Field(default_factory=list)
    publicationYear: Optional[int] = None
    citations: int = 0

    sourceName: str
    documentUrl: Optional[str] = None
    pdfUrl: Optional[str] = None

    researchField: Optional[str] = None
    applicationCategory: Optional[str] = None

    doi: Optional[str] = None

    confidenceScore: float = Field(default=0.0, ge=0.0, le=1.0)
    confidenceTier: ConfidenceTier = "LOW"
    evidenceType: EvidenceType = "No textual overlap"
    extractedSentence: Optional[str] = None
    linkingVerbs: List[str] = Field(default_factory=list)
    scoreRationale: Optional[str] = None

    patentMetadata: Optional[PatentMetadata] = None
    newsMetadata: Optional[NewsMetadata] = None

    createdAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(populate_by_name=True)
