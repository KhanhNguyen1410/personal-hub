"""`DocumentRepository` on Postgres."""

import uuid
from datetime import datetime

from sqlalchemy import RowMapping, delete, insert, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncEngine

from learning.adapters.db.tables import documents
from learning.application.paging import Keyset, Page, to_page
from learning.domain.documents import Document
from learning.domain.errors import DocumentNotFound


def _to_document(row: RowMapping) -> Document:
    return Document(
        id=row["id"],
        name=row["name"],
        content_type=row["content_type"],
        size_bytes=row["size_bytes"],
        sha256=row["sha256"],
        created_at=row["created_at"],
    )


class SqlDocumentRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def list_recent(self, *, limit: int, after: Keyset[datetime] | None) -> Page[Document]:
        statement = select(documents)
        if after is not None:
            statement = statement.where(
                tuple_(documents.c.created_at, documents.c.id) < tuple_(after.key, after.id)
            )
        statement = statement.order_by(documents.c.created_at.desc(), documents.c.id.desc()).limit(
            limit + 1
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return to_page(
            [_to_document(row) for row in rows],
            limit=limit,
            keyset=lambda document: Keyset(key=document.created_at, id=document.id),
        )

    async def get(self, document_id: uuid.UUID) -> Document:
        async with self._engine.connect() as conn:
            result = await conn.execute(select(documents).where(documents.c.id == document_id))
            row = result.mappings().first()
        if row is None:
            raise DocumentNotFound(str(document_id))
        return _to_document(row)

    async def add(self, document: Document) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                insert(documents).values(
                    id=document.id,
                    name=document.name,
                    content_type=document.content_type,
                    size_bytes=document.size_bytes,
                    sha256=document.sha256,
                    created_at=document.created_at,
                )
            )

    async def rename(self, document_id: uuid.UUID, name: str, content_type: str) -> Document:
        async with self._engine.begin() as conn:
            result = await conn.execute(
                update(documents)
                .where(documents.c.id == document_id)
                .values(name=name, content_type=content_type)
                .returning(*documents.c)
            )
            row = result.mappings().first()
        if row is None:
            raise DocumentNotFound(str(document_id))
        return _to_document(row)

    async def delete(self, document_id: uuid.UUID) -> None:
        async with self._engine.begin() as conn:
            deleted = await conn.scalar(
                delete(documents).where(documents.c.id == document_id).returning(documents.c.id)
            )
        if deleted is None:
            raise DocumentNotFound(str(document_id))
