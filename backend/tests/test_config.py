import pytest
from app.core.config import Settings, get_settings


def test_settings_load():
    """Vérifie le chargement des paramètres par défaut sans erreur."""
    settings = get_settings()
    assert settings.app_name == "RecoverAI"
    assert settings.jwt_algorithm == "HS256"
    assert settings.jwt_access_token_expire_minutes == 30
    assert "redis" in settings.redis_url
    assert isinstance(settings.cors_origins, list)
