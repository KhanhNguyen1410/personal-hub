"""Errors of the use cases and adapters; those of the rules themselves are in `domain/errors.py`."""

from ops.domain.errors import OpsError


class ProbeUnavailable(OpsError):  # noqa: N818 - names the situation, not a fault class
    """Temporal did not answer, so nothing is known about the workers. Not "they are dead"."""


class IncidentAlreadyOpen(OpsError):  # noqa: N818
    """The component has an open incident; it can have only one."""


class IncidentNotFound(OpsError):  # noqa: N818
    """No incident has this id."""


class InvalidCursor(OpsError):  # noqa: N818
    """A paging cursor is not one this service produced."""
