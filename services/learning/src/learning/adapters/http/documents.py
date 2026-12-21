"""`/v1/documents`: upload, list, rename, download, delete. Thin, like the other routers."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from hub_common.auth import require_scope
from learning.adapters.http.paging import (
    DEFAULT_LIMIT,
    LimitQuery,
    decode_cursor,
    encode_cursor,
    parse_timestamp,
)
from learning.application.documents import DeleteDocument, RenameDocument, UploadDocument
from learning.application.ports import DocumentRepository, Storage
from learning.domain.documents import Document
from learning.domain.errors import DocumentTooLarge

READ = Depends(require_scope("learning:read"))
WRITE = Depends(require_scope("learning:write"))


class DocumentOut(BaseModel):
    id: uuid.UUID
    name: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class DocumentPage(BaseModel):
    items: list[DocumentOut]
    next_cursor: str | None


class RenameBody(BaseModel):
    name: str


def _out(document: Document) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        name=document.name,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        sha256=document.sha256,
        created_at=document.created_at,
    )


def content_disposition(name: str) -> str:
    """An `attachment` header that no file name can break out of.

    WATCH: phần `filename=` cố định là "document"; tên thật chỉ nằm ở `filename*` đã percent-encode
    (`safe=""` mã hoá cả `'`, `*`, `"`, `;`, CR, LF), nên không chèn được header hay tham số.
    """
    return f"attachment; filename=\"document\"; filename*=UTF-8''{quote(name, safe='')}"


def _declared_length(request: Request) -> int | None:
    raw = request.headers.get("content-length")
    try:
        return int(raw) if raw is not None else None
    except ValueError:
        return None  # not trusted anyway: the real bytes are counted while writing


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentsDeps:
    """What the router needs: reads go to the port, writes to the use cases."""

    documents: DocumentRepository
    storage: Storage
    upload: UploadDocument
    rename: RenameDocument
    delete: DeleteDocument


def build_documents_router(deps: DocumentsDeps) -> APIRouter:
    documents, storage = deps.documents, deps.storage
    upload, rename, delete = deps.upload, deps.rename, deps.delete
    router = APIRouter(prefix="/v1/documents", tags=["documents"])

    @router.get("", dependencies=[READ])
    async def list_documents(
        limit: LimitQuery = DEFAULT_LIMIT, cursor: str | None = None
    ) -> DocumentPage:
        after = decode_cursor(cursor, parse_timestamp) if cursor else None
        page = await documents.list_recent(limit=limit, after=after)
        return DocumentPage(
            items=[_out(document) for document in page.items],
            next_cursor=encode_cursor(page.next) if page.next else None,
        )

    @router.post("", status_code=status.HTTP_201_CREATED, dependencies=[WRITE])
    async def upload_document(request: Request, name: str) -> DocumentOut:
        # LEARN: body là byte thô đọc từng khối từ `request.stream()`, không multipart, nên RAM
        # không tăng theo cỡ file. Header Content-Length chỉ để từ chối sớm; số byte thật mới đúng.
        declared = _declared_length(request)
        if declared is not None and declared > upload.max_bytes:
            message = f"the file is larger than {upload.max_bytes} bytes"
            raise DocumentTooLarge(message)
        return _out(await upload(name, request.stream()))

    @router.put("/{document_id}", dependencies=[WRITE])
    async def rename_document(document_id: uuid.UUID, body: RenameBody) -> DocumentOut:
        return _out(await rename(document_id, body.name))

    @router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[WRITE])
    async def delete_document(document_id: uuid.UUID) -> Response:
        await delete(document_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get("/{document_id}/content", dependencies=[READ])
    async def download_document(document_id: uuid.UUID) -> StreamingResponse:
        document = await documents.get(document_id)
        # Opened before the response starts, so a missing file is a clean 500, not a cut-off body.
        body = await storage.open(document.id.hex)
        return StreamingResponse(
            body,
            media_type=document.content_type,
            headers={
                "Content-Disposition": content_disposition(document.name),
                "Content-Length": str(document.size_bytes),
                "X-Content-Type-Options": "nosniff",
                # Defence in depth: even if a browser opened the file inline, it runs in a sandbox.
                "Content-Security-Policy": "sandbox",
            },
        )

    return router
