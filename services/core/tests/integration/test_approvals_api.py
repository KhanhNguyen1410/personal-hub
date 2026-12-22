"""`/v1/approvals` over HTTP on a real Postgres: idempotent create, one decision wins, expiry."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from core_api import CLIENT_SECRET, PASSWORD, Api
from core_app import build_api
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.temporal.signals import TemporalApprovalSignaler
from hub_common.db import DatabaseSettings
from hub_common.temporal import TemporalSettings

pytestmark = pytest.mark.integration

APPROVALS = "/v1/approvals"
ROUNDS = 20
WORKER_SCOPES = ("approval:create", "approval:read", "notify:send")
BOT_SCOPES = ("approval:read", "approval:decide")
USER_SCOPES = ("hub:read", "approval:read", "approval:decide")
# Nothing listens there: Temporal is down.
DEAD_TEMPORAL = TemporalSettings(address="127.0.0.1:1", connect_timeout_seconds=1)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def user_token(api: Api, scopes: tuple[str, ...] = USER_SCOPES) -> str:
    await api.add_user(scopes=scopes)
    response = await api.client.post(
        "/v1/auth/login", json={"username": "khanh", "password": PASSWORD}
    )
    return str(response.json()["access_token"])


async def client_token(api: Api, client_id: str, scopes: tuple[str, ...]) -> str:
    await api.add_client(client_id, scopes)
    form = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": CLIENT_SECRET,
    }
    return str((await api.client.post("/v1/auth/token", data=form)).json()["access_token"])


async def create(
    api: Api, worker: str, key: str | None = None, ttl: int = 7200
) -> dict[str, object]:
    body = {
        "kind": "reschedule",
        "title": "Dời 2 task quá hạn sang hôm nay",
        "details": {"count": 2},
        "workflow_id": "learning.morning-plan",
        "idempotency_key": key or str(uuid.uuid4()),
        "ttl_seconds": ttl,
    }
    response = await api.client.post(APPROVALS, json=body, headers=bearer(worker))
    assert response.status_code in {200, 201}, response.text
    return dict(response.json())


async def decide(api: Api, token: str, approval_id: object, decision: str) -> tuple[int, str]:
    response = await api.client.post(
        f"{APPROVALS}/{approval_id}/decision", json={"decision": decision}, headers=bearer(token)
    )
    body = response.json()
    return response.status_code, str(body.get("type") or body.get("status"))


@pytest.fixture
async def tokens(api: Api) -> dict[str, str]:
    return {
        "user": await user_token(api),
        "worker": await client_token(api, "learning-worker", WORKER_SCOPES),
        "bot": await client_token(api, "telegram-bot", BOT_SCOPES),
    }


async def test_create_is_idempotent_on_key(api: Api, tokens: dict[str, str]) -> None:
    body = {
        "kind": "reschedule",
        "title": "t",
        "details": {},
        "workflow_id": "wf",
        "idempotency_key": "wf:run:reschedule:1",
        "ttl_seconds": 60,
    }

    first = await api.client.post(APPROVALS, json=body, headers=bearer(tokens["worker"]))
    second = await api.client.post(APPROVALS, json=body, headers=bearer(tokens["worker"]))

    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["status"] == "pending"
    assert api.notifier.events.count(("approval_requested", "info")) == 1


@pytest.mark.parametrize("ttl", [29, 86401])
async def test_ttl_outside_bounds_is_422(api: Api, tokens: dict[str, str], ttl: int) -> None:
    body = {
        "kind": "k",
        "title": "t",
        "workflow_id": "wf",
        "idempotency_key": "x",
        "ttl_seconds": ttl,
    }

    response = await api.client.post(APPROVALS, json=body, headers=bearer(tokens["worker"]))

    assert response.status_code == 422


async def test_get_and_list_show_the_approval(api: Api, tokens: dict[str, str]) -> None:
    created = await create(api, tokens["worker"])

    one = await api.client.get(f"{APPROVALS}/{created['id']}", headers=bearer(tokens["bot"]))
    page = await api.client.get(f"{APPROVALS}?status=pending", headers=bearer(tokens["user"]))
    missing = await api.client.get(f"{APPROVALS}/{uuid.uuid4()}", headers=bearer(tokens["user"]))

    assert one.json()["title"] == "Dời 2 task quá hạn sang hôm nay"
    assert [item["id"] for item in page.json()["items"]] == [created["id"]]
    assert missing.json()["type"] == "urn:hub:problem:approval-not-found"


async def test_decision_wakes_the_workflow(api: Api, tokens: dict[str, str]) -> None:
    created = await create(api, tokens["worker"])

    status, outcome = await decide(api, tokens["user"], created["id"], "approve")

    assert (status, outcome) == (200, "approved")
    assert api.signaler is not None
    assert api.signaler.woken == [("learning.morning-plan", uuid.UUID(str(created["id"])))]


async def test_concurrent_hub_and_telegram_decisions_only_one_wins(
    api: Api, tokens: dict[str, str]
) -> None:
    for _ in range(ROUNDS):
        created = await create(api, tokens["worker"])

        results = await asyncio.gather(
            decide(api, tokens["user"], created["id"], "approve"),
            decide(api, tokens["bot"], created["id"], "reject"),
        )

        assert sorted(status for status, _ in results) == [200, 409]
        loser = next(outcome for status, outcome in results if status == 409)
        assert loser == "urn:hub:problem:approval-already-decided"
    async with api.engine.connect() as conn:
        audited = (
            await conn.execute(
                text("SELECT count(*) FROM core.audit_log WHERE action = 'approval_decided'")
            )
        ).scalar_one()
    assert audited == ROUNDS


async def test_decision_after_expiry_is_409_expired(api: Api, tokens: dict[str, str]) -> None:
    created = await create(api, tokens["worker"], ttl=30)
    async with api.engine.begin() as conn:
        await conn.execute(
            text("UPDATE core.approvals SET expires_at = now() - interval '1 second'")
        )

    assert await decide(api, tokens["user"], created["id"], "approve") == (
        409,
        "urn:hub:problem:approval-expired",
    )


async def test_expire_after_decision_returns_the_decision(api: Api, tokens: dict[str, str]) -> None:
    created = await create(api, tokens["worker"])
    await decide(api, tokens["user"], created["id"], "approve")

    response = await api.client.post(
        f"{APPROVALS}/{created['id']}/expire", headers=bearer(tokens["worker"])
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"


async def test_expire_pending_then_decide_is_expired(api: Api, tokens: dict[str, str]) -> None:
    created = await create(api, tokens["worker"])

    expired = await api.client.post(
        f"{APPROVALS}/{created['id']}/expire", headers=bearer(tokens["worker"])
    )

    assert expired.json()["status"] == "expired"
    assert (await decide(api, tokens["bot"], created["id"], "approve"))[0] == 409


async def test_concurrent_decide_and_expire_one_wins(api: Api, tokens: dict[str, str]) -> None:
    for _ in range(ROUNDS):
        created = await create(api, tokens["worker"])

        decided, expired = await asyncio.gather(
            decide(api, tokens["user"], created["id"], "approve"),
            api.client.post(
                f"{APPROVALS}/{created['id']}/expire", headers=bearer(tokens["worker"])
            ),
        )

        final = expired.json()["status"]
        if decided[0] == 200:
            assert final == "approved"
        else:
            assert (decided, final) == ((409, "urn:hub:problem:approval-expired"), "expired")


async def test_decision_records_channel_from_token_not_body(
    api: Api, tokens: dict[str, str]
) -> None:
    created = await create(api, tokens["worker"])

    response = await api.client.post(
        f"{APPROVALS}/{created['id']}/decision",
        json={"decision": "approve", "decided_via": "telegram"},
        headers=bearer(tokens["user"]),
    )

    assert response.json()["decided_via"] == "hub"


async def test_worker_client_cannot_decide(api: Api, tokens: dict[str, str]) -> None:
    created = await create(api, tokens["worker"])
    worker_decider = await client_token(api, "rogue", ("approval:decide",))

    status, outcome = await decide(api, worker_decider, created["id"], "approve")

    assert (status, outcome) == (403, "urn:hub:problem:decision-not-allowed")


async def test_scopes_are_enforced(api: Api, tokens: dict[str, str]) -> None:
    created = await create(api, tokens["worker"])
    reader = await user_token(api, scopes=("hub:read", "approval:read"))

    assert (await decide(api, reader, created["id"], "approve"))[0] == 403
    assert (await decide(api, tokens["worker"], created["id"], "approve"))[0] == 403
    body = {
        "kind": "k",
        "title": "t",
        "workflow_id": "w",
        "idempotency_key": "k",
        "ttl_seconds": 60,
    }
    assert (
        await api.client.post(APPROVALS, json=body, headers=bearer(tokens["bot"]))
    ).status_code == 403


@pytest.fixture
async def api_without_temporal(
    engine: AsyncEngine, migrated_database: DatabaseSettings, tmp_path: Path
) -> AsyncIterator[Api]:
    signaler = TemporalApprovalSignaler(DEAD_TEMPORAL, delays=(0, 0), timeout_seconds=1)
    async with build_api(engine, migrated_database, tmp_path, signaler=signaler) as built:
        yield built


async def test_signal_failure_still_returns_200(api_without_temporal: Api) -> None:
    api = api_without_temporal
    created = await create(api, await client_token(api, "learning-worker", WORKER_SCOPES))

    status, outcome = await decide(api, await user_token(api), created["id"], "reject")

    assert (status, outcome) == (200, "rejected")


async def test_core_starts_and_logs_in_when_temporal_is_down(api_without_temporal: Api) -> None:
    api = api_without_temporal

    ready = await api.client.get("/health/ready")
    token = await user_token(api)

    assert ready.status_code == 200
    assert token
