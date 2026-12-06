import logging

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING

from app.config import settings

logger = logging.getLogger("ramanlink_eng.database")

client: AsyncIOMotorClient = AsyncIOMotorClient(
    settings.MONGODB_URL,
    maxPoolSize=50,
    minPoolSize=10,
)

db: AsyncIOMotorDatabase = client[settings.DATABASE_NAME]


def get_db() -> AsyncIOMotorDatabase:
    return db


async def _ensure_users_indexes() -> None:
    await db.users.create_index("email", unique=True, name="uq_users_email")


async def _ensure_search_runs_indexes() -> None:
    await db.search_runs.create_index(
        [("userId", ASCENDING), ("createdAt", DESCENDING)],
        name="ix_search_runs_userId_createdAt",
    )


async def _ensure_literature_records_indexes() -> None:
    await db.literature_records.create_index(
        [
            ("runId", ASCENDING),
            ("docType", ASCENDING),
            ("publicationYear", DESCENDING),
            ("confidenceScore", DESCENDING),
        ],
        name="ix_literature_records_runId_docType_year_score",
    )


async def _ensure_saved_library_indexes() -> None:
    await db.saved_library.create_index(
        [("userId", ASCENDING), ("recordId", ASCENDING)],
        name="uq_saved_library_userId_recordId",
        unique=True,
    )


async def init_indexes() -> None:
    logger.info("Ensuring MongoDB indexes for database '%s'", settings.DATABASE_NAME)
    await _ensure_users_indexes()
    await _ensure_search_runs_indexes()
    await _ensure_literature_records_indexes()
    await _ensure_saved_library_indexes()
    logger.info("MongoDB index setup complete")


async def close_db_connection() -> None:
    client.close()
