from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import (
    Application,
    ApplicationStatus,
    Container,
    Environment,
    Role,
    User,
)
from app.database.seeds import seed_environments, seed_roles


def test_seed_roles_idempotent(db_session: Session):
    """Vérifie que seed_roles est reproductible et n'insère pas de doublons."""
    roles_1 = seed_roles(db_session)
    db_session.commit()
    assert len(roles_1) == 2
    assert "admin" in roles_1
    assert "operator" in roles_1

    # Deuxième appel : les rôles existants doivent être réutilisés sans lever d'erreur
    roles_2 = seed_roles(db_session)
    db_session.commit()
    assert roles_1["admin"].id == roles_2["admin"].id
    assert roles_1["operator"].id == roles_2["operator"].id

    total = db_session.query(Role).count()
    assert total == 2


def test_seed_environments_idempotent(db_session: Session):
    """Vérifie que seed_environments est reproductible et n'insère pas de doublons."""
    envs_1 = seed_environments(db_session)
    db_session.commit()
    assert len(envs_1) == 3
    assert envs_1["production"].is_production is True
    assert envs_1["development"].is_production is False
    assert envs_1["testing"].is_production is False

    envs_2 = seed_environments(db_session)
    db_session.commit()
    assert envs_1["production"].id == envs_2["production"].id
    assert envs_1["development"].id == envs_2["development"].id
    assert envs_1["testing"].id == envs_2["testing"].id

    total = db_session.query(Environment).count()
    assert total == 3


def test_environment_production_consistency_check(db_session: Session):
    """Vérifie la contrainte de cohérence entre le nom de l'environnement et is_production."""
    # 1. Erreur Python immédiate via validator
    with pytest.raises(ValueError, match="Incohérence"):
        Environment(name="production", is_production=False)

    with pytest.raises(ValueError, match="Incohérence"):
        Environment(name="development", is_production=True)


@pytest.mark.parametrize(
    ("name", "is_production", "accepted"),
    [
        ("production", True, True),
        ("development", False, True),
        ("production", False, False),
        ("testing", True, False),
    ],
)
def test_environment_check_constraint_at_database_level(
    db_session: Session, name: str, is_production: bool, accepted: bool
):
    """Vérifie la contrainte CHECK en base, en contournant le validateur Python."""
    stmt = text("INSERT INTO environments (name, is_production) VALUES (:name, :is_production)")
    params = {"name": name, "is_production": is_production}
    if accepted:
        db_session.execute(stmt, params)
        db_session.commit()
    else:
        with pytest.raises(IntegrityError):
            db_session.execute(stmt, params)
            db_session.commit()
        db_session.rollback()


def test_environment_check_constraint_matches_migration():
    """Garantit que la contrainte du modèle est identique à celle de la migration Alembic."""
    migration = (
        Path(__file__).resolve().parents[1]
        / "alembic" / "versions" / "74dfddddea08_create_core_models_role_user_env_app_.py"
    ).read_text(encoding="utf-8")
    constraint = next(
        c for c in Environment.__table__.constraints
        if c.name == "chk_environment_production_consistency"
    )
    assert str(constraint.sqltext) in migration


def test_user_creation_and_relations(db_session: Session):
    """Vérifie la création d'un utilisateur, l'association de son rôle et ses valeurs par défaut."""
    role = Role(name="operator", description="Opérateur")
    db_session.add(role)
    db_session.commit()

    user = User(
        email="operator@recoverai.local",
        hashed_password="fake_argon2_hash",
        full_name="Jean Dupont",
        role_id=role.id,
    )
    db_session.add(user)
    db_session.commit()

    assert user.id is not None
    assert user.is_active is True
    assert user.created_at is not None
    assert user.updated_at is not None
    assert user.role.name == "operator"

    # Vérification unicité de l'email
    duplicate_user = User(
        email="operator@recoverai.local",
        hashed_password="another_hash",
        role_id=role.id,
    )
    db_session.add(duplicate_user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_application_and_container_defaults_and_security_flags(db_session: Session):
    """Vérifie les statuts par défaut de l'application et les drapeaux de sécurité du conteneur."""
    env = Environment(name="development", is_production=False)
    db_session.add(env)
    db_session.commit()

    app = Application(
        name="ecommerce-app",
        environment_id=env.id,
        compose_project="ecommerce",
    )
    db_session.add(app)
    db_session.commit()

    # Statut Application par défaut doit être PENDING
    assert app.status == ApplicationStatus.PENDING
    assert app.created_at is not None

    container = Container(
        docker_id="d1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2",
        name="ecommerce_web_1",
        application_id=app.id,
        image="nginx:alpine",
        service_name="web",
    )
    db_session.add(container)
    db_session.commit()

    # Drapeaux de sécurité : FALSE par défaut (Section 4.3 & 5.3)
    assert container.is_monitored is False
    assert container.is_remediation_allowed is False
    assert container.application.name == "ecommerce-app"


def test_unique_constraints_on_application(db_session: Session):
    """Vérifie les contraintes d'unicité sur les applications au sein d'un environnement."""
    env = Environment(name="testing", is_production=False)
    db_session.add(env)
    db_session.commit()

    app1 = Application(name="api-service", compose_project="api_proj", environment_id=env.id)
    db_session.add(app1)
    db_session.commit()

    # Nom d'application en doublon dans le même environnement
    app_dup_name = Application(name="api-service", compose_project="other_proj", environment_id=env.id)
    db_session.add(app_dup_name)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Même compose_project dans le même environnement
    app_dup_project = Application(name="api-service-2", compose_project="api_proj", environment_id=env.id)
    db_session.add(app_dup_project)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_foreign_key_delete_restrict_protection(db_session: Session):
    """Vérifie que les contraintes RESTRICT protègent les données historiques contre la suppression accidentelle."""
    role = Role(name="admin", description="Admin")
    db_session.add(role)
    db_session.commit()

    user = User(email="admin@recoverai.local", hashed_password="pwd", role_id=role.id)
    db_session.add(user)
    db_session.commit()

    # La suppression d'un rôle associé à un utilisateur doit être bloquée
    db_session.delete(role)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Même test pour Environment -> Application
    env = Environment(name="production", is_production=True)
    db_session.add(env)
    db_session.commit()

    app = Application(name="prod-crm", environment_id=env.id)
    db_session.add(app)
    db_session.commit()

    db_session.delete(env)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Même test pour Application -> Container
    container = Container(
        docker_id="container_1234567890",
        name="crm_db",
        application_id=app.id,
        image="postgres:16",
    )
    db_session.add(container)
    db_session.commit()

    db_session.delete(app)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
