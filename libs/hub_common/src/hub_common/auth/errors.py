"""Auth failures. The HTTP mapping lives in `dependencies`, not here."""


class AuthError(Exception):
    """Base of every auth failure."""


class InvalidToken(AuthError):  # noqa: N818 - the name reads like the OAuth error `invalid_token`
    """The token is missing, malformed, forged, expired or not meant for this API.

    # WATCH: một thông điệp cố định, không nói token sai ở đâu, để không thành "oracle" cho kẻ dò.
    """

    def __init__(self) -> None:
        super().__init__("Invalid token")


class InsufficientScope(AuthError):  # noqa: N818 - same: OAuth `insufficient_scope`
    """The token is valid but lacks a scope the endpoint needs."""

    def __init__(self, required: str) -> None:
        super().__init__(f"Scope required: {required}")
        self.required = required


class KeysUnavailable(AuthError):  # noqa: N818 - a state of the service, not a bad request
    """No signing key has ever been fetched, so no token can be judged yet.

    # WATCH: không phải 401. 401 làm SPA đá người dùng ra trang login, trong khi token không sai;
    # lỗi nằm ở phía ta (core chưa lên).
    """

    def __init__(self) -> None:
        super().__init__("Signing keys are not available yet")


class ServiceTokenUnavailable(AuthError):  # noqa: N818 - a state of `core`, not a bad request
    """`core` cannot hand out a service token now (network error, timeout, 5xx); retry later."""


class ServiceTokenRejected(AuthError):  # noqa: N818
    """`core` refused this service's credentials or scopes; retrying the same ones is useless."""
