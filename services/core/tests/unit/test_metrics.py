"""Auth outcomes (spec §3.4) and alerts that could not be delivered, as counters."""

import pytest
from core_fakes import FakeAudit
from prometheus_client import REGISTRY

from core.adapters.metrics import MeteredAuditLog

COUNTED = (
    "login_succeeded",
    "login_failed",
    "login_mfa_failed",
    "login_blocked",
    "refresh_reused",
    "reauthentication_failed",
    "mfa_setup_rejected",
)


def events() -> dict[str, float]:
    return {
        sample.labels["event"]: sample.value
        for metric in REGISTRY.collect()
        for sample in metric.samples
        if sample.name == "hub_auth_events_total"
    }


@pytest.mark.parametrize("action", COUNTED)
async def test_login_outcomes_and_refresh_reuse_are_counted(action: str) -> None:
    before, audit = events(), FakeAudit()

    await MeteredAuditLog(audit).record(action, actor="khanh", ip="1.2.3.4", details={"a": 1})

    assert events()[action] == before[action] + 1
    assert [(e.action, e.actor, e.ip, e.details) for e in audit.entries] == [
        (action, "khanh", "1.2.3.4", {"a": 1})
    ]


async def test_other_actions_are_recorded_but_not_counted() -> None:
    before, audit = events(), FakeAudit()

    await MeteredAuditLog(audit).record("logout_all", actor="khanh", ip=None)

    assert events() == before
    assert set(before) == set(COUNTED)
    assert len(audit.entries) == 1


async def test_known_addresses_still_come_from_the_audit_log() -> None:
    audit = MeteredAuditLog(FakeAudit())
    await audit.record("login_succeeded", actor="khanh", ip="1.2.3.4")

    assert await audit.recent_successful_ips("khanh", limit=5) == ["1.2.3.4"]
