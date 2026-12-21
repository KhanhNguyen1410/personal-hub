"""Uploading, renaming and deleting documents. Bytes go to `Storage`, the record to the database."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import structlog

from learning.application.ports import Clock, DocumentRepository, Storage
from learning.domain.documents import Document, clean_file_name, content_type_for
from learning.domain.errors import DocumentNotFound, EmptyDocument

log = structlog.get_logger()


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadDocument:
    documents: DocumentRepository
    storage: Storage
    clock: Clock
    max_bytes: int

    async def __call__(self, name: str, chunks: AsyncIterator[bytes]) -> Document:
        """Store the bytes, then the record; undo the first if the second fails.

        Raises:
            InvalidText: bad file name (nothing is read).
            DocumentTooLarge: more than `max_bytes` arrived.
            EmptyDocument: no bytes arrived.
        """
        clean_name = clean_file_name(name)
        document_id = uuid.uuid4()
        key = document_id.hex
        stored = await self.storage.save(key, chunks, max_bytes=self.max_bytes)
        if stored.size_bytes == 0:
            await self.storage.delete(key)
            message = "the file has no content"
            raise EmptyDocument(message)
        document = Document(
            id=document_id,
            name=clean_name,
            content_type=content_type_for(clean_name),
            size_bytes=stored.size_bytes,
            sha256=stored.sha256,
            created_at=self.clock(),
        )
        # WATCH: BaseException để cả CancelledError (client ngắt lúc đang ghi DB) cũng dọn file.
        try:
            await self.documents.add(document)
        except BaseException:
            # shield: lần huỷ thứ hai không được bỏ dở việc dọn.
            await asyncio.shield(self._discard_unless_saved(document_id))
            raise
        return document

    async def _discard_unless_saved(self, document_id: uuid.UUID) -> None:
        """Delete the file only when the row is certainly not there.

        LEARN: kết nối rớt đúng lúc COMMIT thì Postgres có thể đã ghi dòng. Xoá file lúc đó tạo ra
        dòng trỏ vào file không còn, tệ hơn một file mồ côi (ADR-008), nên không chắc thì giữ file.
        """
        try:
            await self.documents.get(document_id)
        except DocumentNotFound:
            await self.storage.delete(document_id.hex)
        except Exception:
            log.exception("document_file_kept", document_id=str(document_id))


@dataclass(frozen=True, slots=True, kw_only=True)
class RenameDocument:
    documents: DocumentRepository

    async def __call__(self, document_id: uuid.UUID, name: str) -> Document:
        clean_name = clean_file_name(name)
        return await self.documents.rename(document_id, clean_name, content_type_for(clean_name))


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteDocument:
    documents: DocumentRepository
    storage: Storage

    async def __call__(self, document_id: uuid.UUID) -> None:
        # LEARN: xoá dòng DB trước, file sau: lỗi giữa chừng chỉ để lại file mồ côi (tốn chỗ),
        # không bao giờ để lại dòng trỏ vào file không còn (người dùng thấy lỗi 500).
        await self.documents.delete(document_id)
        try:
            await self.storage.delete(document_id.hex)
        except Exception:
            log.exception("document_file_orphaned", document_id=str(document_id))
