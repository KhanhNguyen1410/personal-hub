"""How each exception of `learning` looks to a client (RFC 9457). Each task adds its own rows."""

from starlette.requests import ClientDisconnect

from hub_common.web import ProblemSpec
from learning.domain.errors import (
    AnchorNotInColumn,
    BodyTooLarge,
    DocumentTooLarge,
    EmptyDocument,
    InvalidCursor,
    InvalidMove,
    InvalidText,
    NotFoundError,
    NotReadyError,
    StoredFileMissing,
    VersionConflict,
)

PROBLEMS: dict[type[Exception], ProblemSpec] = {
    NotReadyError: ProblemSpec(status=503, slug="not-ready", title="Service not ready"),
    InvalidText: ProblemSpec(status=422, slug="invalid-text", title="Invalid text"),
    InvalidCursor: ProblemSpec(status=400, slug="invalid-cursor", title="Invalid cursor"),
    NotFoundError: ProblemSpec(status=404, slug="not-found", title="Not found"),
    VersionConflict: ProblemSpec(status=409, slug="version-conflict", title="Version conflict"),
    AnchorNotInColumn: ProblemSpec(status=409, slug="stale-position", title="Stale position"),
    DocumentTooLarge: ProblemSpec(
        status=413, slug="document-too-large", title="Document too large"
    ),
    BodyTooLarge: ProblemSpec(status=413, slug="body-too-large", title="Body too large"),
    InvalidMove: ProblemSpec(status=422, slug="invalid-move", title="Invalid move"),
    EmptyDocument: ProblemSpec(status=422, slug="empty-document", title="Empty document"),
    # WATCH: detail của lỗi này không được chứa đường dẫn; chỉ ném với thông điệp cố định.
    StoredFileMissing: ProblemSpec(
        status=500, slug="stored-file-missing", title="Stored file missing"
    ),
    # LEARN: client ngắt giữa chừng lúc upload là chuyện bình thường, không phải lỗi 500 của ta.
    ClientDisconnect: ProblemSpec(
        status=400, slug="client-disconnected", title="Client disconnected"
    ),
}
