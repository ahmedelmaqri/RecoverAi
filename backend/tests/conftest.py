from collections.abc import AsyncGenerator, Generator
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.rate_limit import get_login_limiter
from app.core.security import create_access_token, hash_password
from app.database import get_db
from app.database.models import Base, User
from app.database.seeds import seed_environments, seed_roles
from app.main import app

# Base de données isolée en mémoire pour les tests Pytest
TEST_DATABASE_URL = "sqlite:///:memory:"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


# Activer la vérification des clés étrangères pour SQLite
@event.listens_for(test_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(
    bind=test_engine,
    class_=Session,
    expire_on_commit=False,
)


@pytest.fixture(autouse=True)
def init_test_db():
    """Initialise et nettoie le schéma de la base de données de test pour chaque test."""
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(autouse=True)
def reset_login_limiter():
    """Évite que les échecs de connexion d'un test ne bloquent les tests suivants."""
    get_login_limiter().clear()
    yield
    get_login_limiter().clear()


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Fournit une session de base de données isolée pour les tests."""
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def override_get_db(db_session: Session):
    """Remplace la dépendance get_db par la session de test."""
    def _override():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override
    yield
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
async def client(override_get_db) -> AsyncGenerator[AsyncClient, None]:
    """Client HTTP asynchrone pour tester l'API FastAPI."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest.fixture
def seeded_users(db_session: Session) -> dict[str, User]:
    """Rôles et environnements des seeds + un Admin et un Operator actifs."""
    roles = seed_roles(db_session)
    seed_environments(db_session)
    admin = User(
        email="admin@recoverai.local",
        hashed_password=hash_password("AdminSecret123!"),
        full_name="Alice Admin",
        role_id=roles["admin"].id,
    )
    operator = User(
        email="operator@recoverai.local",
        hashed_password=hash_password("OperatorSecret123!"),
        full_name="Bob Operator",
        role_id=roles["operator"].id,
    )
    db_session.add_all([admin, operator])
    db_session.commit()
    return {"admin": admin, "operator": operator}


def _auth_headers(user: User, role: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id=user.id, role=role)}"}


@pytest.fixture
def admin_headers(seeded_users: dict[str, User]) -> dict[str, str]:
    return _auth_headers(seeded_users["admin"], "admin")


@pytest.fixture
def operator_headers(seeded_users: dict[str, User]) -> dict[str, str]:
    return _auth_headers(seeded_users["operator"], "operator")
