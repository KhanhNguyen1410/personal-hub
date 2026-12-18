"""Exception tree of `core`. Every error the service raises on purpose derives from `CoreError`."""


class CoreError(Exception):
    """Base of all `core` errors."""


class NotReadyError(CoreError):
    """The service is alive but cannot do its work yet, e.g. the database is unreachable."""


class InvalidCredentials(CoreError):  # noqa: N818 - reads like the OAuth error `invalid_credentials`
    """Wrong username or wrong password.

    # WATCH: một thông điệp cố định cho cả hai trường hợp, để không dò được username nào tồn tại.
    """

    def __init__(self) -> None:
        super().__init__("Invalid username or password")


class LoginBlocked(CoreError):  # noqa: N818 - a state, not a failure of the code
    """Too many failed attempts from this address (Task 9)."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many failed login attempts")
        self.retry_after = retry_after


class ClientAddressUnknown(CoreError):  # noqa: N818
    """The peer address is missing or not an IP, so the per-IP backoff cannot be applied."""

    def __init__(self) -> None:
        super().__init__("Client address could not be determined")


class RefreshRejected(CoreError):  # noqa: N818
    """The refresh token is unknown, expired or revoked (Task 8)."""


class RefreshReused(CoreError):  # noqa: N818
    """A refresh token that was already rotated came back: the family is compromised (Task 8)."""


class OriginNotAllowed(CoreError):  # noqa: N818
    """A cookie-based request came from an origin other than the Hub's own (CSRF defence)."""

    def __init__(self) -> None:
        super().__init__("Origin not allowed")
