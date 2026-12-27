from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.pagination import Page
from app.core.validators import normalize_email

RoleName = Literal["admin", "operator"]

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128


class UserCreate(BaseModel):
    """Création d'un compte par un Admin."""
    email: str
    password: str = Field(..., min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)
    full_name: Optional[str] = Field(None, max_length=100)
    role: RoleName = "operator"
    is_active: bool = True

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v)


class UserUpdate(BaseModel):
    """Modification partielle d'un compte (seuls les champs envoyés sont appliqués)."""
    full_name: Optional[str] = Field(None, max_length=100)
    role: Optional[RoleName] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(None, min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)


class UserResponse(BaseModel):
    """Vue publique d'un utilisateur (jamais le hash du mot de passe)."""
    id: int
    email: str
    full_name: Optional[str] = None
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class UserCounts(BaseModel):
    total: int
    active: int
    active_admins: int


class UserPage(Page[UserResponse]):
    """Le total paginé suit les filtres. Les compteurs couvrent tous les comptes."""
    counts: UserCounts
