from datetime import timedelta
import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_argon2_hashing_and_verification():
    """Vérifie le hachage et la vérification de mot de passe avec Argon2."""
    raw_password = "SuperSecretPassword123!"
    hashed = hash_password(raw_password)

    assert hashed != raw_password
    assert "$argon2" in hashed

    # Vérification correcte
    assert verify_password(raw_password, hashed) is True

    # Rejet d'un mauvais mot de passe
    assert verify_password("WrongPassword123!", hashed) is False
    assert verify_password("", hashed) is False


def test_jwt_generation_and_decoding():
    """Vérifie la génération et le décodage d'un token JWT valide."""
    user_id = 42
    role = "admin"
    token = create_access_token(user_id=user_id, role=role)

    assert isinstance(token, str)

    payload = decode_access_token(token)
    assert payload["sub"] == "42"
    assert payload["role"] == "admin"
    assert "exp" in payload
    assert "iat" in payload


def test_jwt_expiration():
    """Vérifie le rejet d'un token JWT expiré."""
    user_id = 10
    role = "operator"
    # Token expiré il y a 10 secondes
    expired_token = create_access_token(
        user_id=user_id,
        role=role,
        expires_delta=timedelta(seconds=-10),
    )

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired_token)


def test_jwt_tampered_signature():
    """Vérifie le rejet d'un token JWT avec signature altérée ou falsifiée."""
    settings = get_settings()
    user_id = 99
    role = "admin"
    valid_token = create_access_token(user_id=user_id, role=role)

    # 1. Token avec signature altérée (caractères valides base64url pour tester la vérification cryptographique)
    parts = valid_token.split(".")
    assert len(parts) == 3
    # Inverser des caractères dans la signature sans corrompre le padding
    tampered_sig = parts[2][:-2] + ("AA" if parts[2][-2:] != "AA" else "BB")
    tampered_token = f"{parts[0]}.{parts[1]}.{tampered_sig}"

    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(tampered_token)

    # 2. Token signé avec une autre clé secrète
    fraudulent_token = jwt.encode(
        {"sub": "99", "role": "admin", "exp": 9999999999},
        "fraudulent_secret_key_1234567890",
        algorithm="HS256",
    )
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(fraudulent_token)
