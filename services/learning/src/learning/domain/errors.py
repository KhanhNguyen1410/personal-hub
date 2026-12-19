"""Exception tree of `learning`; every deliberate error derives from `LearningError`."""


class LearningError(Exception):
    """Base of all `learning` errors."""


class NotReadyError(LearningError):
    """The service is alive but cannot do its work yet, e.g. the database is unreachable."""
