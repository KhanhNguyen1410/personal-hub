"""How each exception of `learning` looks to a client (RFC 9457). Each task adds its own rows."""

from hub_common.web import ProblemSpec
from learning.domain.errors import NotReadyError

PROBLEMS: dict[type[Exception], ProblemSpec] = {
    NotReadyError: ProblemSpec(status=503, slug="not-ready", title="Service not ready"),
}
