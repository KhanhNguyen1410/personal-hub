"""The client-credentials use case."""

import pytest
from core_fakes import DUMMY_HASH, GOOD_HASH, FakeAudit, FakeIssuer, FakeNotifier, PasswordsSpy

from core.application.client_credentials import IssueServiceToken
from core.domain.clients import ServiceClient
from core.domain.errors import InvalidClient, ScopeNotAllowed

SECRET = "right-password"  # what PasswordsSpy accepts against GOOD_HASH


class FakeClients:
    def __init__(self, *clients: ServiceClient) -> None:
        self.by_id = {client.client_id: client for client in clients}

    async def get(self, client_id: str) -> ServiceClient | None:
        return self.by_id.get(client_id)


def client(client_id: str = "telegram-bot", *, disabled: bool = False) -> ServiceClient:
    return ServiceClient(
        client_id=client_id,
        secret_hash=GOOD_HASH,
        allowed_scopes=frozenset({"approval:read", "approval:decide"}),
        disabled=disabled,
    )


@pytest.fixture
def passwords() -> PasswordsSpy:
    return PasswordsSpy()


@pytest.fixture
def audit() -> FakeAudit:
    return FakeAudit()


@pytest.fixture
def notifier() -> FakeNotifier:
    return FakeNotifier()


def use_case(
    passwords: PasswordsSpy, audit: FakeAudit, notifier: FakeNotifier, *clients: ServiceClient
) -> IssueServiceToken:
    return IssueServiceToken(
        clients=FakeClients(*clients),
        passwords=passwords,
        issuer=FakeIssuer(),
        audit=audit,
        notifier=notifier,
        dummy_hash=DUMMY_HASH,
    )


async def test_valid_secret_gets_token_with_requested_scope(
    passwords: PasswordsSpy, audit: FakeAudit, notifier: FakeNotifier
) -> None:
    issue = use_case(passwords, audit, notifier, client())

    issued = await issue(client_id="telegram-bot", client_secret=SECRET, scope="approval:read")

    assert issued.token == "service-token-for-telegram-bot:approval:read"
    assert [entry.action for entry in audit.entries] == ["service_token_issued"]


async def test_empty_scope_means_all_allowed(
    passwords: PasswordsSpy, audit: FakeAudit, notifier: FakeNotifier
) -> None:
    issue = use_case(passwords, audit, notifier, client())

    issued = await issue(client_id="telegram-bot", client_secret=SECRET, scope="  ")

    assert issued.token == "service-token-for-telegram-bot:approval:decide approval:read"


async def test_unknown_client_still_runs_argon2_against_dummy_hash(
    passwords: PasswordsSpy, audit: FakeAudit, notifier: FakeNotifier
) -> None:
    issue = use_case(passwords, audit, notifier, client())

    with pytest.raises(InvalidClient):
        await issue(client_id="ghost", client_secret=SECRET, scope=None)

    assert passwords.verified_hashes == [DUMMY_HASH]


@pytest.mark.parametrize(
    "case",
    [("ghost", SECRET, False), ("telegram-bot", "wrong", False), ("telegram-bot", SECRET, True)],
    ids=["unknown", "wrong-secret", "disabled"],
)
async def test_every_bad_client_raises_the_same_error(
    passwords: PasswordsSpy, audit: FakeAudit, notifier: FakeNotifier, case: tuple[str, str, bool]
) -> None:
    client_id, secret, disabled = case
    issue = use_case(passwords, audit, notifier, client(disabled=disabled))

    with pytest.raises(InvalidClient) as err:
        await issue(client_id=client_id, client_secret=secret, scope=None)

    assert str(err.value) == "Client authentication failed"


async def test_denial_is_audited_and_notified_as_warning(
    passwords: PasswordsSpy, audit: FakeAudit, notifier: FakeNotifier
) -> None:
    issue = use_case(passwords, audit, notifier, client())

    with pytest.raises(InvalidClient):
        await issue(client_id="telegram-bot", client_secret="wrong", scope=None)

    assert [(e.action, e.actor) for e in audit.entries] == [
        ("service_token_denied", "client:telegram-bot")
    ]
    assert notifier.events == [("service_token_denied", "warning")]


async def test_scope_not_allowed_is_denied_and_audited(
    passwords: PasswordsSpy, audit: FakeAudit, notifier: FakeNotifier
) -> None:
    issue = use_case(passwords, audit, notifier, client())

    with pytest.raises(ScopeNotAllowed):
        await issue(client_id="telegram-bot", client_secret=SECRET, scope="hub:read")

    assert audit.entries[0].details == {"reason": "invalid_scope"}
    assert notifier.events == [("service_token_denied", "warning")]
