"""Verify tokens issued by `core`, offline, the same way in every service."""

from hub_common.auth.claims import ALGORITHM, AUDIENCE, LEEWAY_SECONDS, TokenClaims
from hub_common.auth.dependencies import AuthState, current_claims, install_auth, require_scope
from hub_common.auth.errors import (
    AuthError,
    InsufficientScope,
    InvalidToken,
    KeysUnavailable,
    ServiceTokenRejected,
    ServiceTokenUnavailable,
)
from hub_common.auth.keys import JWKSClient, KeySource, StaticKeySource
from hub_common.auth.service_token import (
    ServiceClientSettings,
    ServiceTokenAuth,
    ServiceTokenProvider,
)
from hub_common.auth.settings import AuthSettings
from hub_common.auth.verify import verify_token

__all__ = [
    "ALGORITHM",
    "AUDIENCE",
    "LEEWAY_SECONDS",
    "AuthError",
    "AuthSettings",
    "AuthState",
    "InsufficientScope",
    "InvalidToken",
    "JWKSClient",
    "KeySource",
    "KeysUnavailable",
    "ServiceClientSettings",
    "ServiceTokenAuth",
    "ServiceTokenProvider",
    "ServiceTokenRejected",
    "ServiceTokenUnavailable",
    "StaticKeySource",
    "TokenClaims",
    "current_claims",
    "install_auth",
    "require_scope",
    "verify_token",
]
