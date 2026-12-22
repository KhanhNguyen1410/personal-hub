"""Service clients: other services that log in with a client id and secret (OAuth2 §4.4)."""

from dataclasses import dataclass, field

from core.domain.errors import ScopeNotAllowed


@dataclass(frozen=True, slots=True, kw_only=True)
class ServiceClient:
    client_id: str
    # WATCH: repr=False như User.password_hash, để hash không lọt vào log.
    secret_hash: str = field(repr=False)
    allowed_scopes: frozenset[str]
    disabled: bool


def grant_scopes(client: ServiceClient, requested: frozenset[str] | None) -> frozenset[str]:
    """The scopes the token gets: all allowed ones, or exactly the requested ones.

    Raises:
        ScopeNotAllowed: a requested scope is outside what the client may have.
    """
    if requested is None:
        return client.allowed_scopes
    # LEARN: từ chối cả request thay vì lặng lẽ cắt bớt scope (RFC 6749 cho phép cả hai):
    # client cấu hình sai thì lỗi ngay khi lấy token, không phải 403 khó hiểu về sau.
    extra = requested - client.allowed_scopes
    if extra:
        raise ScopeNotAllowed(extra)
    return requested
