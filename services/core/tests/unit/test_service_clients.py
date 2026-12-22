"""Which scopes a service client may get."""

import pytest

from core.domain.clients import ServiceClient, grant_scopes
from core.domain.errors import ScopeNotAllowed

WORKER = ServiceClient(
    client_id="learning-worker",
    secret_hash="hash:secret",
    allowed_scopes=frozenset({"approval:create", "notify:send"}),
    disabled=False,
)


def test_requested_scope_outside_allowed_is_rejected() -> None:
    with pytest.raises(ScopeNotAllowed, match="hub:read"):
        grant_scopes(WORKER, frozenset({"notify:send", "hub:read"}))


def test_no_requested_scope_grants_all_allowed() -> None:
    assert grant_scopes(WORKER, None) == WORKER.allowed_scopes


def test_requested_subset_is_granted_as_asked() -> None:
    assert grant_scopes(WORKER, frozenset({"notify:send"})) == {"notify:send"}


def test_repr_does_not_show_the_secret_hash() -> None:
    assert "hash:secret" not in repr(WORKER)
