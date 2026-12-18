"""`/.well-known/*`: key discovery for the other services. The gateway does not route these."""

from typing import Any

from fastapi import APIRouter

from core.adapters.keys.keyring import Keyring, public_jwks


def build_wellknown_router(*, keyring: Keyring, issuer: str, internal_url: str) -> APIRouter:
    router = APIRouter(prefix="/.well-known", tags=["discovery"])

    @router.get("/jwks.json")
    async def jwks() -> dict[str, Any]:
        return public_jwks(keyring)

    @router.get("/openid-configuration")
    async def openid_configuration() -> dict[str, Any]:
        return {
            "issuer": issuer,
            # WATCH: jwks_uri là địa chỉ nội bộ (service gọi nhau trong mạng Compose); gateway
            # không công bố đường này ra ngoài.
            "jwks_uri": f"{internal_url}/.well-known/jwks.json",
            "token_endpoint": f"{issuer}/v1/auth/login",
            "id_token_signing_alg_values_supported": ["RS256"],
        }

    return router
