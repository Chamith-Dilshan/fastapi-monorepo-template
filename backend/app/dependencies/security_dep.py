from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from app.core.cache import redis_cache
from app.core.exceptions import NotFoundException, UnauthorizedException
from app.core.security import (
    decode_token,
    oauth2_scheme,
)
from app.dependencies.database_dep import SessionDep
from app.models.user import User, UserRole
from app.services.user_service import UserService

_CURRENT_USER_CACHE_TTL_SECONDS = 60


def _current_user_cache_key(user_id: UUID) -> str:
    return f"user:v1:{user_id}"


def _serialize_current_user(user: User) -> dict[str, str | bool]:
    return {
        "id": str(user.id),
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "role": user.role.value,
        "is_active": user.is_active,
        "is_verified": user.is_verified,
        "is_2fa_enabled": user.is_2fa_enabled,
        "created_at": user.created_at.isoformat(),
        "updated_at": user.updated_at.isoformat(),
    }


def _cached_user_string(value: dict, field: str) -> str:
    field_value = value[field]
    if not isinstance(field_value, str):
        raise TypeError(f"Invalid cached user field: {field}")
    return field_value


def _cached_user_bool(value: dict, field: str) -> bool:
    field_value = value[field]
    if not isinstance(field_value, bool):
        raise TypeError(f"Invalid cached user field: {field}")
    return field_value


def _deserialize_current_user(value: object) -> User:
    if not isinstance(value, dict):
        raise TypeError("Invalid cached user")

    return User(
        id=UUID(_cached_user_string(value, "id")),
        email=_cached_user_string(value, "email"),
        first_name=_cached_user_string(value, "first_name"),
        last_name=_cached_user_string(value, "last_name"),
        role=UserRole(_cached_user_string(value, "role")),
        is_active=_cached_user_bool(value, "is_active"),
        is_verified=_cached_user_bool(value, "is_verified"),
        is_2fa_enabled=_cached_user_bool(value, "is_2fa_enabled"),
        created_at=datetime.fromisoformat(_cached_user_string(value, "created_at")),
        updated_at=datetime.fromisoformat(_cached_user_string(value, "updated_at")),
        hashed_password=None,
    )


# --- Dependency: get current user (injected into protected routes) ---
async def get_current_user_dep(
    request: Request,
    token: Annotated[str, Depends(oauth2_scheme)],
    db: SessionDep,
) -> User:
    # decode_token (app.core.security) already raises 401 on an invalid/
    # expired token. get_user (UserService) already raises NotFoundException
    # if the id it decoded doesn't exist. Either way this function only
    # ever returns a real User or raises — callers don't need a None check.
    service = UserService(db)
    token_data = decode_token(token)
    try:
        if request.method.upper() in {"GET", "HEAD"}:
            cache_key = _current_user_cache_key(token_data.user_id)

            async def load_user() -> dict[str, str | bool]:
                return _serialize_current_user(
                    await service.get_user(token_data.user_id)
                )

            cached_user = await redis_cache.get_or_load(
                cache_key, load_user, _CURRENT_USER_CACHE_TTL_SECONDS
            )
            try:
                user = _deserialize_current_user(cached_user)
            except KeyError, TypeError, ValueError:
                await redis_cache.invalidate(cache_key)
                user = await service.get_user(token_data.user_id)
        else:
            user = await service.get_user(token_data.user_id)
    except NotFoundException:
        # A validly signed token for an account that has since been deleted
        # is an authentication failure (401), not "resource not found" (404).
        raise UnauthorizedException(message="Could not validate credentials") from None

    # Check status on every request: committed account changes invalidate the
    # cached snapshot before it can authorize the next request. Roles are read
    # from the snapshot or PostgreSQL, never from the token.
    if not user.is_active:
        raise UnauthorizedException(message="This account has been disabled")

    return user


# Reusable alias — import this instead of redefining it per router.
CurrentUser = Annotated[User, Depends(get_current_user_dep)]
