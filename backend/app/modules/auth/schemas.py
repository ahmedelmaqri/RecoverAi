from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.validators import normalize_email


class LoginRequest(BaseModel):
    """Requête de connexion."""
    email: str = Field(..., description="Adresse email de l'utilisateur")
    password: str = Field(..., min_length=8, description="Mot de passe utilisateur")

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, v: str) -> str:
        return normalize_email(v)


class TokenResponse(BaseModel):
    """Réponse contenant le token d'accès JWT."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(..., description="Durée de validité en secondes")


class LogoutResponse(BaseModel):
    """Réponse de confirmation de fin de session côté client."""
    message: str = "Déconnexion réussie."


class UserMeResponse(BaseModel):
    """Profil résumé de l'utilisateur connecté."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: Optional[str] = None
    role: str
    is_active: bool
