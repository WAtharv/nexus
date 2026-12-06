from datetime import datetime, timedelta, timezone
from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

from app.config import settings
from app.database import get_db
from app.models.user import UserInDB, UserLogin, UserRegister, UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
# auto_error=False so a request bearing no Authorization header falls through
# to the `?token=` query param instead of hard-failing here - used only by
# get_current_user_flexible(), for the SSE stream endpoint that browser
# EventSource/fetch-based clients can't always attach a custom header to.
_optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return pwd_context.verify(plain_password, password_hash)


def create_access_token(subject: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {"sub": subject, "exp": expire}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> str:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    subject = payload.get("sub")
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return subject


async def _load_user_by_id(user_id: str) -> UserInDB:
    db = get_db()
    try:
        raw_user = await db.users.find_one({"_id": ObjectId(user_id)})
    except InvalidId:
        raw_user = None

    if raw_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    raw_user["_id"] = str(raw_user["_id"])
    return UserInDB(**raw_user)


async def get_current_user(token: str = Depends(oauth2_scheme)) -> UserInDB:
    return await _load_user_by_id(decode_access_token(token))


async def get_current_user_flexible(
    header_token: Optional[str] = Depends(_optional_oauth2_scheme),
    token: Optional[str] = Query(default=None, description="JWT access token (SSE clients that can't set headers)"),
) -> UserInDB:
    """Same as get_current_user, but also accepts the token as a `?token=`
    query param - for the SSE stream endpoint, where a native EventSource
    can't attach an Authorization header."""
    raw_token = header_token or token
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await _load_user_by_id(decode_access_token(raw_token))


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: UserRegister) -> UserResponse:
    db = get_db()

    existing = await db.users.find_one({"email": payload.email})
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = UserInDB(
        fullName=payload.fullName,
        email=payload.email,
        passwordHash=hash_password(payload.password),
        engineeringField=payload.engineeringField,
    )
    document = user.model_dump(by_alias=True)
    document["_id"] = ObjectId(user.id)
    await db.users.insert_one(document)

    return user.to_response()


@router.post("/login", response_model=LoginResponse)
async def login(payload: UserLogin) -> LoginResponse:
    db = get_db()
    raw_user = await db.users.find_one({"email": payload.email})
    if raw_user is None or not verify_password(payload.password, raw_user["passwordHash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    access_token = create_access_token(subject=str(raw_user["_id"]))
    raw_user["_id"] = str(raw_user["_id"])
    user = UserInDB(**raw_user)
    return LoginResponse(access_token=access_token, user=user.to_response())


@router.get("/me", response_model=UserResponse)
async def read_current_user(current_user: UserInDB = Depends(get_current_user)) -> UserResponse:
    return current_user.to_response()
