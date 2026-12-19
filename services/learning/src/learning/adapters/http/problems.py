"""How each exception of `learning` looks to a client (RFC 9457). Each task adds its own rows."""

from hub_common.web import ProblemSpec
from learning.domain.errors import (
    AnchorNotInColumn,
    InvalidCursor,
    InvalidText,
    NotFoundError,
    NotReadyError,
    VersionConflict,
)

PROBLEMS: dict[type[Exception], ProblemSpec] = {
    NotReadyError: ProblemSpec(status=503, slug="not-ready", title="Service not ready"),
    InvalidText: ProblemSpec(status=422, slug="invalid-text", title="Invalid text"),
    InvalidCursor: ProblemSpec(status=400, slug="invalid-cursor", title="Invalid cursor"),
    NotFoundError: ProblemSpec(status=404, slug="not-found", title="Not found"),
    VersionConflict: ProblemSpec(status=409, slug="version-conflict", title="Version conflict"),
    AnchorNotInColumn: ProblemSpec(status=409, slug="stale-position", title="Stale position"),
}
