"""Password hashing with argon2id."""

import asyncio

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError


class Argon2Passwords:
    """`PasswordVerifier` backed by argon2-cffi's defaults (argon2id)."""

    def __init__(self, hasher: PasswordHasher | None = None) -> None:
        self._hasher = hasher or PasswordHasher()

    async def verify(self, password_hash: str, password: str) -> bool:
        # WATCH: argon2 tốn CPU và chặn thread; gọi thẳng trong `async def` sẽ treo event loop.
        return await asyncio.to_thread(self._verify, password_hash, password)

    def _verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except VerificationError, InvalidHashError:
            # VerifyMismatch is a VerificationError; a malformed stored hash is just "no match".
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        return self._hasher.check_needs_rehash(password_hash)

    def hash_blocking(self, password: str) -> str:
        """For startup code that runs outside the event loop, e.g. building the dummy hash."""
        return self._hasher.hash(password)

    async def hash(self, password: str) -> str:
        return await asyncio.to_thread(self._hasher.hash, password)
