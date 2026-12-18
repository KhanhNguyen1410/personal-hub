"""`GET /v1/me`: who the access token belongs to."""

import uuid

from fastapi import APIRouter, Depends

from core.application.ports import UserRepository
from hub_common.auth import InvalidToken, TokenClaims, require_scope


def build_me_router(*, users: UserRepository) -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["me"])

    @router.get("/me")
    async def me(claims: TokenClaims = Depends(require_scope("hub:read"))) -> dict[str, object]:  # noqa: B008
        try:
            user = await users.get(uuid.UUID(claims.subject))
        except ValueError as err:
            raise InvalidToken() from err
        if user is None:
            # A valid token of a user that no longer exists is not a valid session.
            raise InvalidToken
        return {"sub": claims.subject, "username": user.username, "scopes": sorted(claims.scopes)}

    return router
