"""Exception tree of `core`. Every error the service raises on purpose derives from `CoreError`."""


class CoreError(Exception):
    """Base of all `core` errors."""


class NotReadyError(CoreError):
    """The service is alive but cannot do its work yet, e.g. the database is unreachable."""
