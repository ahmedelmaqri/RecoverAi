import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Role, User
from app.modules.auth.service import create_initial_admin


def test_create_initial_admin_idempotent(db_session: Session, monkeypatch):
    """Vérifie la création reproductible de l'administrateur initial via configuration."""
    # Créer d'abord le rôle admin requis
    admin_role = Role(name="admin", description="Administrateur")
    db_session.add(admin_role)
    db_session.commit()

    # Configurer les variables d'environnement de test
    monkeypatch.setattr(get_settings(), "initial_admin_email", "sysadmin@recoverai.local")
    monkeypatch.setattr(get_settings(), "initial_admin_password", "SuperInitPassword2026!")

    # Premier appel : création
    admin_1 = create_initial_admin(db_session)
    assert admin_1 is not None
    assert admin_1.email == "sysadmin@recoverai.local"
    assert admin_1.role.name == "admin"
    assert admin_1.is_active is True

    # Deuxième appel : idempotence sans doublon
    admin_2 = create_initial_admin(db_session)
    assert admin_2.id == admin_1.id

    total_admins = db_session.query(User).filter(User.email == "sysadmin@recoverai.local").count()
    assert total_admins == 1


def test_create_initial_admin_no_config_does_nothing(db_session: Session, monkeypatch):
    """Vérifie qu'aucun admin n'est créé si les variables de config sont absentes."""
    monkeypatch.setattr(get_settings(), "initial_admin_email", None)
    monkeypatch.setattr(get_settings(), "initial_admin_password", None)

    res = create_initial_admin(db_session)
    assert res is None
