"""Exception tree of `core`. Every error the service raises on purpose derives from `CoreError`."""


class CoreError(Exception):
    """Base of all `core` errors."""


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


class InvalidClient(CoreError):  # noqa: N818 - the OAuth error `invalid_client`
    """Unknown client, disabled client or wrong secret: one error for all three.

    # WATCH: giống InvalidCredentials, không để lộ client_id nào tồn tại.
    """

    def __init__(self) -> None:
        super().__init__("Client authentication failed")


class ScopeNotAllowed(CoreError):  # noqa: N818 - the OAuth error `invalid_scope`
    """The client asked for a scope it may not have."""

    def __init__(self, scopes: frozenset[str]) -> None:
        super().__init__(f"Scope not allowed: {' '.join(sorted(scopes))}")


class UnsupportedGrantType(CoreError):  # noqa: N818 - the OAuth error `unsupported_grant_type`
    """`grant_type` is not `client_credentials`; the token endpoint knows no other grant."""

    def __init__(self) -> None:
        super().__init__("Only grant_type=client_credentials is supported")


class InvalidTokenRequest(CoreError):  # noqa: N818 - the OAuth error `invalid_request`
    """The token request is not a well-formed form (missing or repeated parameter, too big)."""


class NotifyFailed(CoreError):  # noqa: N818 - a delivery state, not a bug
    """One channel could not deliver a notification. `FanoutNotifier` logs it and moves on."""


class NotificationNotFound(CoreError):  # noqa: N818
    """No notification has this id."""

    def __init__(self) -> None:
        super().__init__("Notification not found")


class ReservedEvent(CoreError):  # noqa: N818
    """A service tried to post an event name `core` uses for its own security alerts."""


class InvalidCursor(CoreError):  # noqa: N818
    """A `cursor` query parameter this service did not make."""


class ApprovalNotFound(CoreError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__("Approval not found")


class ApprovalAlreadyDecided(CoreError):  # noqa: N818
    """Someone (Hub or Telegram) decided first; the loser of a race gets this."""

    def __init__(self) -> None:
        super().__init__("Approval was already decided")


class ApprovalExpired(CoreError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__("Approval has expired")


class DecisionNotAllowed(CoreError):  # noqa: N818
    """Only a person (Hub) or `telegram-bot` may decide; other services may not."""

    def __init__(self) -> None:
        super().__init__("This client may not decide approvals")


class MfaRequired(CoreError):  # noqa: N818 - a step of the login, not a failure
    """The password is right; the second factor is missing."""

    def __init__(self) -> None:
        super().__init__("A second factor is required")


class InvalidMfaCode(CoreError):  # noqa: N818
    """Wrong, expired or already used code. One message for all three."""

    def __init__(self) -> None:
        super().__init__("Invalid or already used code")


class MfaEnrollmentRequired(CoreError):  # noqa: N818
    """This server requires 2FA and the user has no device: only the server can enrol one."""

    def __init__(self) -> None:
        super().__init__("Two-factor authentication is not set up for this user")


class MfaNotEnrolled(CoreError):  # noqa: N818
    """The user has no confirmed device, so there is nothing to replace."""

    def __init__(self) -> None:
        super().__init__("Two-factor authentication is not set up")


class MfaSetupExpired(CoreError):  # noqa: N818
    """No device is waiting for confirmation, or it waited too long."""

    def __init__(self) -> None:
        super().__init__("The device setup expired, start again")


class MfaUnavailable(CoreError):  # noqa: N818
    """The stored secret cannot be read: `HUB_CORE_MFA_KEY` is missing or is not the right key.

    # WATCH: phải là lỗi, không được coi như "chưa có 2FA": mất khoá mà bỏ qua là mở cửa.
    """

    def __init__(self) -> None:
        super().__init__("Two-factor authentication is unavailable")


class ReauthenticationFailed(CoreError):  # noqa: N818
    """Password or code was wrong while changing security settings; the caller is logged in.

    # WATCH: 403 chứ không 401: FE coi 401 là hết phiên và tự gửi lại request, tức là đoán hai lần.
    """

    def __init__(self) -> None:
        super().__init__("Wrong password or code")


class SetupCodeRejected(CoreError):  # noqa: N818
    """The code typed to confirm a new device does not come from that device."""

    def __init__(self) -> None:
        super().__init__("The code does not match the new device")
