"""`enroll-mfa` and `reset-mfa` against a real Postgres."""

import io
import re
import uuid

import pytest
from core_api import MFA_KEY, PASSWORD, Api, Authenticator
from sqlalchemy import text

from core.adapters.mfa_cli import Console, MfaCliError, enroll_mfa, reset_mfa
from core.settings import CoreSettings

pytestmark = pytest.mark.integration


def settings(**values: object) -> CoreSettings:
    base: dict[str, object] = {
        "public_origin": "https://hub.test",
        "issuer": "https://hub.test/api/core",
        "mfa_key": MFA_KEY,
    }
    return CoreSettings(**(base | values))  # type: ignore[arg-type]


class Operator:
    """Someone at the terminal: reads the printed key, types the code of a phone."""

    def __init__(self, *typed: str) -> None:
        self.out = io.StringIO()
        self.typed = list(typed)

    @property
    def phone(self) -> Authenticator:
        match = re.search(r"\b([A-Z2-7]{32})\b", self.out.getvalue())
        assert match, self.out.getvalue()
        codes = re.findall(r"\b(?:[A-Z2-7]{4}-){3}[A-Z2-7]{4}\b", self.out.getvalue())
        return Authenticator(match.group(1), codes)

    def answer(self, _: str) -> str:
        return self.typed.pop(0) if self.typed else self.phone.code()

    @property
    def console(self) -> Console:
        return Console(ask=self.answer, out=self.out)


async def login_status(api: Api, code: str | None = None) -> int:
    body = {"username": "khanh", "password": PASSWORD, "code": code}
    return (await api.client.post("/v1/auth/login", json=body)).status_code


async def test_enrolling_prints_a_qr_code_and_ten_recovery_codes(api: Api) -> None:
    await api.add_user()
    operator = Operator()

    await enroll_mfa(api.engine, settings(), "khanh", operator.console)

    assert "█" in operator.out.getvalue() or "▀" in operator.out.getvalue()
    assert len(operator.phone.recovery_codes) == 10
    assert await login_status(api) == 401
    assert await login_status(api, operator.phone.code(1)) == 200


async def test_enrolling_ends_the_sessions_opened_with_a_password_only(api: Api) -> None:
    await api.add_user()
    login = await api.client.post(
        "/v1/auth/login", json={"username": "khanh", "password": PASSWORD}
    )
    cookie = login.headers["set-cookie"].split(";")[0]

    await enroll_mfa(api.engine, settings(), "khanh", Operator().console)

    refreshed = await api.client.post("/v1/auth/refresh", headers={"Cookie": cookie})
    assert refreshed.status_code == 401


async def test_mistyped_code_can_be_typed_again(api: Api) -> None:
    await api.add_user()

    await enroll_mfa(api.engine, settings(), "khanh", Operator("000", "nope").console)

    assert await login_status(api) == 401  # 2FA is on


async def test_three_wrong_codes_leave_2fa_off(api: Api) -> None:
    await api.add_user()

    with pytest.raises(MfaCliError, match="wrong code"):
        await enroll_mfa(api.engine, settings(), "khanh", Operator("1", "2", "3").console)

    assert await login_status(api) == 200
    async with api.engine.connect() as conn:
        # Nothing is left for the web to confirm later.
        assert (await conn.execute(text("SELECT count(*) FROM core.user_mfa"))).scalar() == 0


async def test_second_enrolment_is_refused(api: Api) -> None:
    await api.add_user()
    await api.enroll()

    with pytest.raises(MfaCliError, match="reset-mfa"):
        await enroll_mfa(api.engine, settings(), "khanh", Operator().console)


async def test_unknown_user_is_refused(api: Api) -> None:
    for command in (enroll_mfa, reset_mfa):
        with pytest.raises(MfaCliError, match="no user"):
            await command(api.engine, settings(), "nobody", Operator().console)


async def test_missing_key_is_explained(api: Api) -> None:
    await api.add_user()
    keyless = settings(mfa_required=False, mfa_key=None)

    with pytest.raises(MfaCliError, match="HUB_CORE_MFA_KEY"):
        await enroll_mfa(api.engine, keyless, "khanh", Operator().console)


async def test_reset_works_without_the_key_and_is_audited(api: Api) -> None:
    # The key may be exactly what was lost, so removing a device must not need it.
    await api.add_user()
    await api.enroll()
    keyless = settings(mfa_required=False, mfa_key=None)

    await reset_mfa(api.engine, keyless, "khanh", Operator().console)

    assert await login_status(api) == 200
    async with api.engine.connect() as conn:
        actor = (
            await conn.execute(text("SELECT actor FROM core.audit_log WHERE action = 'mfa_reset'"))
        ).scalar_one()
    assert uuid.UUID(actor)


async def test_reset_without_a_device_says_so(api: Api) -> None:
    await api.add_user()

    with pytest.raises(MfaCliError, match="no device"):
        await reset_mfa(api.engine, settings(), "khanh", Operator().console)


async def test_leaving_at_the_prompt_forgets_the_setup(api: Api) -> None:
    # The key is on the terminal by now, so the web must not be able to confirm it later.
    await api.add_user()

    def leave(_: str) -> str:
        raise EOFError

    with pytest.raises(EOFError):
        await enroll_mfa(api.engine, settings(), "khanh", Console(ask=leave, out=io.StringIO()))

    async with api.engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM core.user_mfa"))).scalar() == 0
