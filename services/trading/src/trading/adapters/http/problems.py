"""How each exception of `trading` looks to a client (RFC 9457). Each task adds its own rows."""

from hub_common.web import ProblemSpec

PROBLEMS: dict[type[Exception], ProblemSpec] = {}
