import pytest
from httpx import AsyncClient
from sqlalchemy.orm import Session

from app.core.rate_limit import LoginAttemptLimiter, get_login_limiter
from app.core.security import hash_password
from app.database.models import Role, User

EMAIL = "admin@recoverai.local"
PASSWORD = "AdminSecret123!"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --- Tests unitaires du limiteur -------------------------------------------------


def test_limiter_blocks_after_max_failures():
    clock = FakeClock()
    limiter = LoginAttemptLimiter(max_attempts=3, window_seconds=60, clock=clock)

    for _ in range(2):
        limiter.register_failure("k")
    assert limiter.retry_after("k") == 0

    limiter.register_failure("k")
    assert limiter.retry_after("k") == 60


def test_limiter_unblocks_when_window_slides():
    clock = FakeClock()
    limiter = LoginAttemptLimiter(max_attempts=2, window_seconds=60, clock=clock)

    limiter.register_failure("k")
    clock.now += 30
    limiter.register_failure("k")
    assert limiter.retry_after("k") == 30

    clock.now += 30  # le premier échec sort de la fenêtre
    assert limiter.retry_after("k") == 0


def test_limiter_reset_and_key_isolation():
    limiter = LoginAttemptLimiter(max_attempts=1, window_seconds=60, clock=FakeClock())

    limiter.register_failure("a")
    assert limiter.retry_after("a") > 0
    assert limiter.retry_after("b") == 0

    limiter.reset("a")
    assert limiter.retry_after("a") == 0


def test_limiter_rejects_invalid_configuration():
    with pytest.raises(ValueError):
        LoginAttemptLimiter(max_attempts=0, window_seconds=60)


# --- Tests de l'endpoint /auth/login ---------------------------------------------


@pytest.fixture
def admin_user(db_session: Session) -> User:
    role = Role(name="admin", description="Administrateur")
    db_session.add(role)
    db_session.commit()
    user = User(email=EMAIL, hashed_password=hash_password(PASSWORD), role_id=role.id)
    db_session.add(user)
    db_session.commit()
    return user


async def _login(client: AsyncClient, email: str, password: str):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


async def _exhaust_attempts(client: AsyncClient, email: str = EMAIL) -> None:
    for _ in range(get_login_limiter().max_attempts):
        response = await _login(client, email, "WrongPassword!")
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_login_returns_429_after_too_many_failures(client: AsyncClient, admin_user):
    await _exhaust_attempts(client)

    # Même avec le bon mot de passe, la tentative est refusée pendant le blocage.
    response = await _login(client, EMAIL, PASSWORD)
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


@pytest.mark.asyncio
async def test_login_block_is_per_email(client: AsyncClient, admin_user):
    await _exhaust_attempts(client, email="someone.else@recoverai.local")

    response = await _login(client, EMAIL, PASSWORD)
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_successful_login_resets_failure_counter(client: AsyncClient, admin_user):
    max_attempts = get_login_limiter().max_attempts
    for _ in range(max_attempts - 1):
        assert (await _login(client, EMAIL, "WrongPassword!")).status_code == 401

    assert (await _login(client, EMAIL, PASSWORD)).status_code == 200

    # Le compteur est remis à zéro : de nouveaux échecs ne bloquent pas immédiatement.
    assert (await _login(client, EMAIL, "WrongPassword!")).status_code == 401
    assert (await _login(client, EMAIL, PASSWORD)).status_code == 200


@pytest.mark.asyncio
async def test_email_case_does_not_bypass_limit(client: AsyncClient, admin_user):
    await _exhaust_attempts(client)

    response = await _login(client, EMAIL.upper(), PASSWORD)
    assert response.status_code == 429
