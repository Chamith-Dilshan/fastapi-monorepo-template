"""The real `get_db` (not the fixture override every other test uses): what
commits, what rolls back, and deliberate security exceptions."""

from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.core.database as database
from app.core.exceptions import (
    InvalidOTPException,
    NotFoundException,
    RefreshTokenReuseException,
)
from app.core.security import get_password_hash
from app.models.otp_code import OTPCode, OTPPurpose
from app.models.user import User
from app.services.otp_service import OTPService

pytestmark = pytest.mark.usefixtures("reset_database")


@pytest_asyncio.fixture
async def factory(db_engine, monkeypatch):
    session_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    monkeypatch.setattr(database, "AsyncSessionFactory", session_factory)
    return session_factory


async def _exists(factory, email: str) -> bool:
    async with factory() as session:
        result = await session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none() is not None


def _user(email: str) -> User:
    return User(
        email=email,
        hashed_password=get_password_hash("x"),
        first_name="A",
        last_name="B",
    )


async def _write_then(email: str, exception: Exception | None):
    gen = database.get_db()
    session: AsyncSession = await gen.__anext__()
    session.add(_user(email))
    await session.flush()
    if exception is None:
        with pytest.raises(StopAsyncIteration):
            await gen.__anext__()
    else:
        with pytest.raises(type(exception)):
            await gen.athrow(exception)


@pytest.mark.asyncio
async def test_clean_return_commits(factory):
    await _write_then("ok@example.com", None)
    assert await _exists(factory, "ok@example.com")


@pytest.mark.asyncio
async def test_an_exception_rolls_everything_back(factory):
    await _write_then("gone@example.com", ValueError("boom"))
    assert not await _exists(factory, "gone@example.com")


@pytest.mark.asyncio
async def test_an_ordinary_app_exception_also_rolls_back(factory):
    await _write_then("gone2@example.com", NotFoundException(message="nope"))
    assert not await _exists(factory, "gone2@example.com")


@pytest.mark.asyncio
async def test_token_reuse_exception_commits_despite_failing(factory):
    # Revoking a compromised token family must survive the 401.
    await _write_then("kept@example.com", RefreshTokenReuseException())
    assert await _exists(factory, "kept@example.com")


@pytest.mark.asyncio
async def test_wrong_otp_attempt_is_committed_when_request_fails(factory):
    async with factory() as seed_session:
        user = _user("otp@example.com")
        seed_session.add(user)
        await seed_session.flush()
        otp = OTPCode(
            user_id=user.id,
            purpose=OTPPurpose.EMAIL_VERIFICATION,
            code_hash=get_password_hash("correct-code"),
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
        seed_session.add(otp)
        await seed_session.commit()
        user_id, otp_id = user.id, otp.id

    request = database.get_db()
    session: AsyncSession = await request.__anext__()
    user = await session.get(User, user_id)
    assert user is not None

    with pytest.raises(InvalidOTPException) as raised:
        await OTPService(session).verify(
            user, OTPPurpose.EMAIL_VERIFICATION, "wrong-code"
        )

    with pytest.raises(InvalidOTPException):
        await request.athrow(raised.value)

    async with factory() as verify_session:
        persisted_otp = await verify_session.get(OTPCode, otp_id)
        assert persisted_otp is not None
        assert persisted_otp.attempts == 1


@pytest.mark.asyncio
async def test_user_cache_invalidation_runs_after_commit_only(factory, monkeypatch):
    class CacheSpy:
        def __init__(self) -> None:
            self.keys: list[str] = []

        async def invalidate(self, key: str) -> None:
            self.keys.append(key)

    cache = CacheSpy()
    monkeypatch.setattr(database, "redis_cache", cache)

    async with factory() as seed_session:
        user = _user("cache-commit@example.com")
        seed_session.add(user)
        await seed_session.commit()
        user_id = user.id

    request = database.get_db()
    session: AsyncSession = await request.__anext__()
    changed_user = await session.get(User, user_id)
    assert changed_user is not None
    changed_user.is_active = False
    database.mark_user_cache_invalidation(session, (user_id,))

    with pytest.raises(StopAsyncIteration):
        await request.__anext__()

    assert cache.keys == [f"user:v1:{user_id}"]

    async with factory() as verify_session:
        committed_user = await verify_session.get(User, user_id)
        assert committed_user is not None
        assert committed_user.is_active is False

    request = database.get_db()
    session = await request.__anext__()
    rolled_back_user = await session.get(User, user_id)
    assert rolled_back_user is not None
    rolled_back_user.is_active = True
    database.mark_user_cache_invalidation(session, (user_id,))

    with pytest.raises(RuntimeError, match="rollback test"):
        await request.athrow(RuntimeError("rollback test"))

    assert cache.keys == [f"user:v1:{user_id}"]
    async with factory() as verify_session:
        persisted_user = await verify_session.get(User, user_id)
        assert persisted_user is not None
        assert persisted_user.is_active is False
