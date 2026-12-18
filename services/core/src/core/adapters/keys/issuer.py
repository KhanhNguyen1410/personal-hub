"""Signs access tokens with the newest key of the keyring."""

import uuid
from datetime import timedelta

import jwt

from core.adapters.keys.keyring import Keyring
from core.application.ports import Clock, IssuedAccessToken
from core.domain.users import User
from hub_common.auth import ALGORITHM, AUDIENCE

ACCESS_TOKEN_TTL = timedelta(minutes=15)


class RsaAccessTokenIssuer:
    def __init__(self, keyring: Keyring, *, issuer: str, clock: Clock) -> None:
        self._keyring = keyring
        self._issuer = issuer
        self._clock = clock

    def issue(self, user: User) -> IssuedAccessToken:
        now = self._clock()
        payload = {
            "iss": self._issuer,
            "aud": AUDIENCE,
            "sub": str(user.id),
            "jti": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + ACCESS_TOKEN_TTL).timestamp()),
            "scope": " ".join(sorted(user.scopes)),
        }
        token = jwt.encode(
            payload,
            self._keyring.private_keys[self._keyring.signing_kid],
            algorithm=ALGORITHM,
            headers={"kid": self._keyring.signing_kid},
        )
        return IssuedAccessToken(token=token, expires_in=int(ACCESS_TOKEN_TTL.total_seconds()))
