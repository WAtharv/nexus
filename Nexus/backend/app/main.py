from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import close_db_connection, init_indexes
from app.routes import auth, correlate, library, runs


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_indexes()
    yield
    await close_db_connection()


app = FastAPI(
    title="RAMANLINK-ENG",
    description="Engineering Literature and Patent Relation Engine",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    # Bearer-token auth doesn't need cookie credentials, and browsers reject a
    # wildcard origin combined with allow_credentials=True anyway.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(correlate.router, prefix="/api")
app.include_router(correlate.suggest_router, prefix="/api")
app.include_router(correlate.results_router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(library.router, prefix="/api")


@app.get("/health", tags=["health"])
async def health_check() -> dict:
    return {"status": "ok", "service": "ramanlink-eng-backend"}
