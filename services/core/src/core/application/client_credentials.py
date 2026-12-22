"""Client credentials grant: a service trades its id and secret for a short access token.

# JAVA≈: phía Authorization Server của Spring Security, `client_credentials` grant.
"""

from dataclasses import dataclass

from core.application.ports import (
    AuditLog,
    IssuedAccessToken,
    Notifier,
    PasswordVerifier,
    ServiceClientRepository,
    ServiceTokenIssuer,
)
from core.domain.clients import ServiceClient, grant_scopes
from core.domain.errors import InvalidClient, ScopeNotAllowed

DENIED = "service_token_denied"


@dataclass(frozen=True, slots=True, kw_only=True)
class IssueServiceToken:
    clients: ServiceClientRepository
    passwords: PasswordVerifier
    issuer: ServiceTokenIssuer
    audit: AuditLog
    notifier: Notifier
    # A valid argon2 hash of a random secret: an unknown client costs as much as a real one.
    dummy_hash: str

    async def __call__(
        self, *, client_id: str, client_secret: str, scope: str | None
    ) -> IssuedAccessToken:
        """A token for `client_id` with the requested scopes (all allowed ones when empty).

        Raises:
            InvalidClient: unknown, disabled or wrong secret, indistinguishable by design.
            ScopeNotAllowed: a requested scope is outside the client's allowed scopes.
        """
        client = await self._authenticate(client_id, client_secret)
        if client is None:
            await self._deny(client_id, "invalid_client")
            raise InvalidClient
        requested = frozenset(scope.split()) if scope and scope.strip() else None
        try:
            scopes = grant_scopes(client, requested)
        except ScopeNotAllowed:
            await self._deny(client_id, "invalid_scope")
            raise
        await self.audit.record(
            "service_token_issued",
            actor=_actor(client_id),
            ip=None,
            details={"scopes": sorted(scopes)},
        )
        return self.issuer.issue_service(client.client_id, scopes)

    async def _authenticate(self, client_id: str, client_secret: str) -> ServiceClient | None:
        client = await self.clients.get(client_id)
        # WATCH: client lạ vẫn chạy argon2 với hash giả, để thời gian trả lời không lộ client nào
        # tồn tại; client bị tắt cũng verify xong rồi mới từ chối, vì cùng lý do.
        target = client.secret_hash if client else self.dummy_hash
        matched = await self.passwords.verify(target, client_secret)
        if client is None or not matched or client.disabled:
            return None
        return client

    async def _deny(self, client_id: str, reason: str) -> None:
        details = {"reason": reason}
        await self.audit.record(DENIED, actor=_actor(client_id), ip=None, details=details)
        await self.notifier.notify(
            DENIED, severity="warning", details={"client_id": client_id, **details}
        )


def _actor(client_id: str) -> str:
    return f"client:{client_id}"
