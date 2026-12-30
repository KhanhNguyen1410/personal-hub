"""How each exception of `ops` looks to a client (RFC 9457). Each task adds its own rows."""

from hub_common.web import ProblemSpec
from ops.application.errors import IncidentNotFound, InvalidCursor

PROBLEMS: dict[type[Exception], ProblemSpec] = {
    InvalidCursor: ProblemSpec(status=400, slug="invalid-cursor", title="Invalid cursor"),
    IncidentNotFound: ProblemSpec(
        status=404, slug="incident-not-found", title="Incident not found"
    ),
}
