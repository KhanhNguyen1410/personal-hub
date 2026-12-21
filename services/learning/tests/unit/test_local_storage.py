"""`LocalStorage` on a real temporary directory: no mocks, the file system is cheap."""

import asyncio
import hashlib
import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from learning.adapters.storage.local import READ_CHUNK_BYTES, LocalStorage
from learning.domain.errors import DocumentTooLarge, StorageNotWritable, StoredFileMissing

FILE_ID = uuid.UUID(int=1).hex  # a valid storage key
LIMIT = 1_000_000


def names(root: Path) -> list[str]:
    return sorted(path.name for path in root.iterdir())


async def chunks(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


async def read_all(stream: AsyncIterator[bytes]) -> bytes:
    return b"".join([part async for part in stream])


async def test_saved_bytes_come_back_with_size_and_sha256(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    payload = os.urandom(READ_CHUNK_BYTES * 2 + 123)  # more than one read block

    stored = await storage.save(FILE_ID, chunks(payload[:1000], payload[1000:]), max_bytes=LIMIT)

    assert stored.size_bytes == len(payload)
    assert stored.sha256 == hashlib.sha256(payload).hexdigest()
    assert await read_all(await storage.open(FILE_ID)) == payload
    assert names(tmp_path) == [FILE_ID]


async def test_open_reads_in_blocks_of_the_chunk_size(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    await storage.save(FILE_ID, chunks(b"x" * (READ_CHUNK_BYTES + 1)), max_bytes=LIMIT)

    sizes = [len(part) async for part in await storage.open(FILE_ID)]

    assert sizes == [READ_CHUNK_BYTES, 1]


async def test_too_large_stream_raises_and_leaves_no_file(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)

    with pytest.raises(DocumentTooLarge):
        await storage.save(FILE_ID, chunks(b"a" * 6, b"b" * 6), max_bytes=10)

    assert names(tmp_path) == []


async def test_stream_of_exactly_the_limit_is_accepted(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)

    stored = await storage.save(FILE_ID, chunks(b"a" * 10), max_bytes=10)

    assert stored.size_bytes == 10


async def test_failure_in_the_middle_leaves_no_file(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)

    async def broken() -> AsyncIterator[bytes]:
        yield b"first block"
        message = "connection reset"
        raise ConnectionResetError(message)

    with pytest.raises(ConnectionResetError):
        await storage.save(FILE_ID, broken(), max_bytes=LIMIT)

    assert names(tmp_path) == []


async def test_cancelled_upload_leaves_no_file(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)

    first_block_written = asyncio.Event()

    async def stalls() -> AsyncIterator[bytes]:
        yield b"first block"
        first_block_written.set()  # asked for the next chunk: the first one is on disk
        await asyncio.sleep(60)  # the client went quiet
        yield b"never"

    upload = asyncio.create_task(storage.save(FILE_ID, stalls(), max_bytes=LIMIT))
    await first_block_written.wait()

    upload.cancel()
    with pytest.raises(asyncio.CancelledError):
        await upload

    assert names(tmp_path) == []


@pytest.mark.parametrize(
    "key", ["../x", "a/b", "", "ABCDEF0123456789abcdef0123456789", f"{FILE_ID}\n"]
)
async def test_key_that_is_not_hex_is_refused(tmp_path: Path, key: str) -> None:
    storage = LocalStorage(tmp_path)

    with pytest.raises(ValueError, match="storage key"):
        await storage.save(key, chunks(b"x"), max_bytes=LIMIT)
    with pytest.raises(ValueError, match="storage key"):
        await storage.open(key)
    with pytest.raises(ValueError, match="storage key"):
        await storage.delete(key)


async def test_opening_a_missing_file_fails_before_the_first_byte(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)

    with pytest.raises(StoredFileMissing) as raised:
        await storage.open(FILE_ID)  # no iteration: the error comes from the await itself

    assert str(tmp_path) not in str(raised.value)


async def test_delete_twice_is_fine(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    await storage.save(FILE_ID, chunks(b"x"), max_bytes=LIMIT)

    await storage.delete(FILE_ID)
    await storage.delete(FILE_ID)

    assert names(tmp_path) == []


def test_unwritable_root_fails_at_startup(tmp_path: Path) -> None:
    not_a_directory = tmp_path / "plain-file"
    not_a_directory.write_bytes(b"")

    with pytest.raises(StorageNotWritable):
        LocalStorage(not_a_directory)


def test_missing_root_fails_at_startup(tmp_path: Path) -> None:
    with pytest.raises(StorageNotWritable):
        LocalStorage(tmp_path / "nowhere")


def test_part_files_left_by_a_crash_are_removed_at_startup(tmp_path: Path) -> None:
    other_id = uuid.UUID(int=2).hex
    (tmp_path / f".{FILE_ID}.part").write_bytes(b"half an upload")
    (tmp_path / other_id).write_bytes(b"a finished file")
    (tmp_path / ".gitkeep").write_bytes(b"")
    (tmp_path / "notes.part").write_bytes(b"not ours")

    LocalStorage(tmp_path)

    assert names(tmp_path) == sorted([".gitkeep", "notes.part", other_id])


async def test_cancel_right_after_the_replace_leaves_no_orphan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = LocalStorage(tmp_path)
    real_replace = os.replace

    def replace_then_cancel(src: Path, dst: Path) -> None:
        real_replace(src, dst)
        raise asyncio.CancelledError

    monkeypatch.setattr("learning.adapters.storage.local.os.replace", replace_then_cancel)

    with pytest.raises(asyncio.CancelledError):
        await storage.save(FILE_ID, chunks(b"abc"), max_bytes=LIMIT)

    assert names(tmp_path) == []
