from datetime import datetime, timezone

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegister(BaseModel):
    fullName: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    engineeringField: str = Field(min_length=1, max_length=120)


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    id: str
    fullName: str
    email: EmailStr
    engineeringField: str
    createdAt: datetime

    model_config = ConfigDict(from_attributes=True)


class UserInDB(BaseModel):
    id: str = Field(default_factory=lambda: str(ObjectId()), alias="_id")
    fullName: str
    email: EmailStr
    passwordHash: str
    engineeringField: str
    createdAt: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(populate_by_name=True)

    def to_response(self) -> "UserResponse":
        return UserResponse(
            id=self.id,
            fullName=self.fullName,
            email=self.email,
            engineeringField=self.engineeringField,
            createdAt=self.createdAt,
        )
