"""Exception tree of `ops`; every deliberate error derives from `OpsError`."""


class OpsError(Exception):
    """Base of all `ops` errors."""


class PlaybookNotAllowed(OpsError):  # noqa: N818
    """Raised when a playbook request is not allowed by the whitelist."""


class ServiceNotAllowed(OpsError):  # noqa: N818
    """Raised when a service is not allowed by the whitelist."""


class InvalidApprovalId(OpsError):  # noqa: N818
    """Raised when an approval ID is invalid."""
