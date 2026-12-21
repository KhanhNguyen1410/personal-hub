"""`Storage` on a directory of the local disk (a Docker volume in Compose). See ADR-008."""

import asyncio
import hashlib
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import BinaryIO, Final

from learning.application.ports import StoredFile
from learning.domain.errors import DocumentTooLarge, StorageNotWritable, StoredFileMissing

READ_CHUNK_BYTES: Final = 64 * 1024
KEY_PATTERN: Final = re.compile(r"[0-9a-f]{32}")
PART_PATTERN: Final = re.compile(r"\.[0-9a-f]{32}\.part")


def _checked(key: str) -> str:
    # WATCH: fullmatch, không phải match/`$`: `$` chấp nhận một "\n" ở cuối. Khoá chỉ là hex nên
    # không thể chứa "/" hay "..", và đường dẫn không bao giờ đến từ tên file của người dùng.
    if not KEY_PATTERN.fullmatch(key):
        message = "storage key must be 32 lowercase hex characters"
        raise ValueError(message)
    return key


def _write(handle: BinaryIO, chunk: bytes) -> None:
    handle.write(chunk)


def _finish(handle: BinaryIO) -> None:
    handle.flush()
    os.fsync(handle.fileno())


async def _read_blocks(handle: BinaryIO) -> AsyncIterator[bytes]:
    try:
        while block := await asyncio.to_thread(handle.read, READ_CHUNK_BYTES):
            yield block
    finally:
        handle.close()


def _remove_stale_parts(root: Path) -> None:
    """Delete the `.part` files an earlier process left when it died mid-upload.

    WATCH: chỉ đúng khi có một tiến trình `learning` dùng thư mục này (đúng với Compose hiện tại).
    Chạy nhiều bản cùng một volume thì lúc khởi động sẽ xoá nhầm upload đang dở của bản kia.
    """
    for path in root.iterdir():
        if PART_PATTERN.fullmatch(path.name):
            path.unlink(missing_ok=True)


class LocalStorage:
    def __init__(self, root: Path) -> None:
        # Fail at startup, not at the first upload.
        if not root.is_dir() or not os.access(root, os.W_OK | os.X_OK):
            message = f"{root} is not a writable directory"
            raise StorageNotWritable(message)
        self._root = root
        _remove_stale_parts(root)

    def _final(self, key: str) -> Path:
        return self._root / _checked(key)

    def _part(self, key: str) -> Path:
        return self._root / f".{_checked(key)}.part"

    async def save(self, key: str, chunks: AsyncIterator[bytes], *, max_bytes: int) -> StoredFile:
        final, part = self._final(key), self._part(key)
        digest = hashlib.sha256()
        size = 0
        # LEARN: ghi vào `.part`, fsync, rồi os.replace (nguyên tử trên cùng một filesystem): người
        # đọc chỉ thấy file đầy đủ hoặc không thấy gì, kể cả khi máy chết giữa chừng.
        try:
            handle = await asyncio.to_thread(part.open, "xb")
            try:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > max_bytes:
                        message = f"the file is larger than {max_bytes} bytes"
                        raise DocumentTooLarge(message)
                    digest.update(chunk)
                    await asyncio.to_thread(_write, handle, chunk)
                await asyncio.to_thread(_finish, handle)
            finally:
                handle.close()
            await asyncio.to_thread(os.replace, part, final)
        except BaseException:
            # WATCH: BaseException để cả CancelledError dọn `.part`. Dùng unlink đồng bộ (vài micro
            # giây) vì một `await` trong lúc đang bị huỷ có thể bị huỷ tiếp. Cũng xoá file cuối:
            # `os.replace` chạy trong thread nên có thể đã xong khi task bị huỷ, và khoá là id mới
            # nên chưa có dòng DB nào trỏ vào nó.
            part.unlink(missing_ok=True)
            final.unlink(missing_ok=True)
            raise
        return StoredFile(size_bytes=size, sha256=digest.hexdigest())

    async def open(self, key: str) -> AsyncIterator[bytes]:
        path = self._final(key)
        try:
            handle = await asyncio.to_thread(path.open, "rb")
        except FileNotFoundError as err:
            message = "the stored file is missing"
            raise StoredFileMissing(message) from err
        return _read_blocks(handle)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._final(key).unlink, missing_ok=True)
