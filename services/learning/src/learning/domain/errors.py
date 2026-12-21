"""Exception tree of `learning`; every deliberate error derives from `LearningError`."""


class LearningError(Exception):
    """Base of all `learning` errors."""


class NotReadyError(LearningError):
    """The service is alive but cannot do its work yet, e.g. the database is unreachable."""


class InvalidText(LearningError):  # noqa: N818 - reads like the problem slug `invalid-text`
    """A title, description or body breaks the text rules. The message never echoes the content."""


class InvalidCursor(LearningError):  # noqa: N818
    """A paging cursor is not one this service produced."""


class NotFoundError(LearningError):
    """Base of every "no such record" error."""


class TaskNotFound(NotFoundError):  # noqa: N818
    """No task has this id."""


class NoteNotFound(NotFoundError):  # noqa: N818
    """No note has this id."""


class DocumentNotFound(NotFoundError):  # noqa: N818
    """No document has this id."""


class DocumentTooLarge(LearningError):  # noqa: N818
    """An upload is bigger than the configured limit."""


class EmptyDocument(LearningError):  # noqa: N818
    """An upload has no bytes."""


class StoredFileMissing(LearningError):  # noqa: N818
    """The database knows a document but its file is not on disk. The message never names a path."""


class StorageNotWritable(LearningError):  # noqa: N818
    """The directory for uploaded files cannot be written; raised at startup, not per request."""


class VersionConflict(LearningError):  # noqa: N818
    """The record changed since the caller read it; their edit would overwrite someone else's."""


class BodyTooLarge(LearningError):  # noqa: N818
    """A request body is bigger than the endpoint accepts; refused from its declared length."""


class InvalidMove(LearningError):  # noqa: N818
    """A move that makes no sense whatever the data is, e.g. a card placed after itself."""


class AnchorNotInColumn(LearningError):  # noqa: N818
    """A card was dropped after a neighbour that is not in the target column any more."""
