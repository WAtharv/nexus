#!/usr/bin/env bash
# Sets up and starts the RAMANLINK-ENG backend for local development:
#   1. Verify MongoDB is reachable
#   2. Install backend requirements into a local virtualenv
#   3. Seed the database if it's empty
#   4. Start Uvicorn with live reload on http://127.0.0.1:8000
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

log() { echo "[run.sh] $*"; }

PYTHON_BIN="python"
if ! command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python3"
fi

# ---------------------------------------------------------------------------
# 1. MongoDB reachability check
# ---------------------------------------------------------------------------
MONGODB_URL="${MONGODB_URL:-mongodb://localhost:27017}"

if [[ "$MONGODB_URL" == mongodb+srv://* ]]; then
  log "MONGODB_URL uses mongodb+srv:// (managed cluster) — skipping local TCP check."
else
  HOST_PORT="${MONGODB_URL#mongodb://}"
  HOST_PORT="${HOST_PORT%%/*}"
  HOST_PORT="${HOST_PORT%%\?*}"
  MONGO_HOST="${HOST_PORT%%:*}"
  MONGO_PORT="${HOST_PORT##*:}"
  if [[ "$MONGO_PORT" == "$MONGO_HOST" ]]; then
    MONGO_PORT="27017"
  fi

  log "Checking MongoDB at ${MONGO_HOST}:${MONGO_PORT} ..."
  if (exec 3<>"/dev/tcp/${MONGO_HOST}/${MONGO_PORT}") 2>/dev/null; then
    exec 3>&- 3<&- || true
    log "MongoDB is reachable."
  else
    log "ERROR: Cannot reach MongoDB at ${MONGO_HOST}:${MONGO_PORT}."
    log "       Start it locally (e.g. 'mongod', or your OS service manager)"
    log "       or set MONGODB_URL to point at a reachable instance."
    exit 1
  fi
fi

# ---------------------------------------------------------------------------
# 2. Virtualenv + dependency install
# ---------------------------------------------------------------------------
if [ -d ".venv/Scripts" ]; then
  VENV_PY=".venv/Scripts/python.exe"
elif [ -d ".venv/bin" ]; then
  VENV_PY=".venv/bin/python"
else
  log "Creating virtual environment at .venv ..."
  "$PYTHON_BIN" -m venv .venv
  if [ -d ".venv/Scripts" ]; then VENV_PY=".venv/Scripts/python.exe"; else VENV_PY=".venv/bin/python"; fi
fi

log "Installing backend requirements ..."
"$VENV_PY" -m pip install -q -r requirements.txt

# ---------------------------------------------------------------------------
# 3. Seed the database if it's empty
# ---------------------------------------------------------------------------
log "Checking whether the database already has data ..."
DB_STATE="$("$VENV_PY" -c "
import asyncio
from app.database import get_db, close_db_connection

async def check():
    db = get_db()
    count = await db.users.count_documents({})
    await close_db_connection()
    print('EMPTY' if count == 0 else 'NOT_EMPTY')

asyncio.run(check())
" | tail -n 1)"

if [ "$DB_STATE" = "EMPTY" ]; then
  log "Database is empty — running seed script ..."
  "$VENV_PY" -m app.seed
else
  log "Database already contains data — skipping seed."
fi

# ---------------------------------------------------------------------------
# 4. Start the ASGI server
# ---------------------------------------------------------------------------
log "Starting RAMANLINK-ENG backend at http://127.0.0.1:8000 (reload enabled) ..."
exec "$VENV_PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
