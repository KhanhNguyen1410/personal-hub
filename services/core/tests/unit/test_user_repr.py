"""A User must not print its password hash."""

import uuid

from core.domain.users import User


def test_repr_hides_the_password_hash() -> None:
    user = User(
        id=uuid.UUID(int=1),
        username="khanh",
        password_hash="$argon2id$secret-hash",
        scopes=frozenset(),
        token_version=0,
    )

    assert "secret-hash" not in repr(user)
