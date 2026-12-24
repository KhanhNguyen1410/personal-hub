"""Composition root: the only place that builds concrete objects and wires them together."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.approvals import SqlApprovalRepository
from core.adapters.db.audit import SqlAuditLog
from core.adapters.db.login_attempts import SqlLoginAttempts
from core.adapters.db.mfa import SqlMfaRepository
from core.adapters.db.notifications import SqlNotificationRepository
from core.adapters.db.refresh_tokens import SqlRefreshTokenRepository
from core.adapters.db.service_clients import SqlServiceClientRepository
from core.adapters.db.users import SqlUserRepository
from core.adapters.http.approvals import ApprovalsDeps, build_approvals_router
from core.adapters.http.auth import CookiePolicy, build_auth_router, install_auth_problems
from core.adapters.http.me import build_me_router
from core.adapters.http.mfa import MfaDeps, build_mfa_router
from core.adapters.http.notifications import NotificationsDeps, build_notifications_router
from core.adapters.http.registry import build_registry_router
from core.adapters.http.token import build_token_router, install_token_problems
from core.adapters.http.wellknown import build_wellknown_router
from core.adapters.keys.issuer import RsaAccessTokenIssuer
from core.adapters.keys.keyring import Keyring, load_keyring, static_key_source_keys
from core.adapters.metrics import MeteredAuditLog
from core.adapters.mfa_cipher import MfaCipher
from core.adapters.notify.db import DbNotifier
from core.adapters.notify.fanout import FanoutNotifier
from core.adapters.notify.log import LogNotifier
from core.adapters.notify.telegram import TelegramNotifier
from core.adapters.passwords import Argon2Passwords
from core.adapters.registry.file import load_registry
from core.adapters.registry.manifests import HttpManifestFetcher
from core.adapters.temporal.signals import TemporalApprovalSignaler
from core.adapters.totp import TotpCodes
from core.application.approvals import CreateApproval, DecideApproval, ExpireApproval
from core.application.attempts import AttemptGate
from core.application.client_credentials import IssueServiceToken
from core.application.login import Login, LoginPolicy
from core.application.mfa import ConfirmDevice, IssueRecoveryCodes, Reauthenticate, StartDevice
from core.application.notifications import MarkNotificationRead, PostNotification
from core.application.ports import ApprovalSignaler, ManifestFetcher, Notifier
from core.application.refresh import Logout, LogoutAll, RefreshSession
from core.application.registry import GetRegistry
from core.application.second_factor import SecondFactor
from core.domain.errors import (
    ApprovalAlreadyDecided,
    ApprovalExpired,
    ApprovalNotFound,
    DecisionNotAllowed,
    InvalidCursor,
    NotificationNotFound,
    ReservedEvent,
)
from core.settings import CoreSettings
from hub_common.auth import StaticKeySource, install_auth
from hub_common.db import DatabaseSettings, create_database_engine, database_check
from hub_common.log import configure_logging
from hub_common.observe import observe_app, observe_process
from hub_common.otel import ObservabilitySettings
from hub_common.temporal import TemporalSettings
from hub_common.web import ProblemSpec, RequestIdMiddleware, install_problem_handlers
from hub_common.web.health import health_router
from hub_common.web.http_client import internal_client

DUMMY_PASSWORD_BYTES = 16

# LEARN: `not-ready` của /health/ready nay do hub_common.web.health trả trực tiếp (P3 Task 1).
PROBLEMS: dict[type[Exception], ProblemSpec] = {
    NotificationNotFound: ProblemSpec(
        status=404, slug="notification-not-found", title="Notification not found"
    ),
    ReservedEvent: ProblemSpec(status=422, slug="reserved-event", title="Reserved event"),
    InvalidCursor: ProblemSpec(status=400, slug="invalid-cursor", title="Invalid cursor"),
    ApprovalNotFound: ProblemSpec(
        status=404, slug="approval-not-found", title="Approval not found"
    ),
    ApprovalAlreadyDecided: ProblemSpec(
        status=409, slug="approval-already-decided", title="Approval already decided"
    ),
    ApprovalExpired: ProblemSpec(status=409, slug="approval-expired", title="Approval expired"),
    DecisionNotAllowed: ProblemSpec(
        status=403, slug="decision-not-allowed", title="Decision not allowed"
    ),
}
# What core may ask telegram-bot to do with the token it signs for itself (decision #6).
CORE_CLIENT_ID = "core"
CORE_SCOPES = frozenset({"telegram:send"})


@dataclass(frozen=True, slots=True, kw_only=True)
class _Shared:
    """What several routers need; built once in `create_app`."""

    settings: CoreSettings
    engine: AsyncEngine
    keyring: Keyring
    issuer: RsaAccessTokenIssuer
    notifier: Notifier


def create_app(  # noqa: PLR0913 - test seams, all optional; production passes none
    settings: CoreSettings | None = None,
    database: DatabaseSettings | None = None,
    notifier: Notifier | None = None,
    manifest_fetcher: ManifestFetcher | None = None,
    *,
    signaler: ApprovalSignaler | None = None,
) -> FastAPI:
    """Build the FastAPI app; uvicorn calls this with `--factory`.

    Args:
        settings: Service settings; read from `HUB_CORE_*` when omitted.
        database: Database settings; read from `HUB_DB_*` when omitted.
        notifier: An extra channel for alerts (tests spy with it). Alerts always go to the
            database and the log, and to Telegram when `settings.telegram_url` is set.
        manifest_fetcher: Reads service manifests; HTTP with a 2 s timeout when omitted.
        signaler: Wakes workflows after a decision; Temporal from `HUB_TEMPORAL_*` when omitted.
            It connects on first use, so core starts while Temporal is down.

    Returns:
        The app. Its engine is in `app.state.engine` and is disposed on shutdown.
    """
    # WATCH: BaseSettings() đọc env; thiếu biến bắt buộc thì ValidationError ngay ở đây.
    configure_logging()  # before the settings: a bad one must be one JSON line too
    settings = settings or CoreSettings()
    database = database or DatabaseSettings()
    stop_observing = observe_process(ObservabilitySettings(), log_level=settings.log_level)
    # LEARN: engine tạo ngay (nó chỉ kết nối khi dùng lần đầu) để test không cần chạy lifespan;
    # lifespan chỉ lo phần dọn dẹp.
    engine = create_database_engine(database)

    # LEARN: một AsyncClient dùng chung (connection pool); đóng khi tắt service.
    http_client = internal_client()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await http_client.aclose()
        await engine.dispose()
        stop_observing()

    app = FastAPI(lifespan=lifespan, title="hub core")
    app.state.engine = engine
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app, PROBLEMS)
    install_auth_problems(app)
    install_token_problems(app)
    app.include_router(
        health_router(
            checks={"database": database_check(engine)},
            timeout_seconds=settings.readiness_timeout_seconds,
        )
    )
    # WATCH: thư mục khoá rỗng thì load_keyring ném lỗi ngay ở đây: dừng khi khởi động còn hơn
    # chạy được nhưng không ký được token.
    keyring = load_keyring(settings.keys_dir, strict_permissions=settings.strict_key_permissions)
    issuer = RsaAccessTokenIssuer(keyring, issuer=settings.issuer, clock=_utc_now)
    notifications = SqlNotificationRepository(engine)
    relay = _relay(settings, http_client, issuer, notifier)
    shared = _Shared(
        settings=settings,
        engine=engine,
        keyring=keyring,
        issuer=issuer,
        notifier=FanoutNotifier([DbNotifier(notifications, _utc_now), relay]),
    )
    _wire_auth(app, shared)
    _wire_approvals(app, shared, signaler or TemporalApprovalSignaler(TemporalSettings()))
    app.include_router(
        build_notifications_router(
            NotificationsDeps(
                notifications=notifications,
                post=PostNotification(repository=notifications, clock=_utc_now, relay=relay),
                mark_read=MarkNotificationRead(repository=notifications, clock=_utc_now),
            )
        )
    )
    _wire_registry(app, settings, manifest_fetcher or HttpManifestFetcher(http_client))
    observe_app(app, engine)
    return app


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _wire_registry(app: FastAPI, settings: CoreSettings, fetcher: ManifestFetcher) -> None:
    entries = load_registry(settings.registry_file) if settings.registry_file else ()
    registry = GetRegistry(entries=entries, fetcher=fetcher)
    app.include_router(build_registry_router(registry=registry))


def _relay(
    settings: CoreSettings,
    http: httpx.AsyncClient,
    issuer: RsaAccessTokenIssuer,
    extra: Notifier | None,
) -> FanoutNotifier:
    """Channels besides the database: the log, Telegram if configured, and `extra`."""
    channels: list[Notifier] = [LogNotifier()]
    if settings.telegram_url:
        channels.append(
            TelegramNotifier(
                http,
                settings.telegram_url,
                lambda: issuer.issue_service(CORE_CLIENT_ID, CORE_SCOPES).token,
                timeout_seconds=settings.notify_timeout_seconds,
            )
        )
    if extra is not None:
        channels.append(extra)
    return FanoutNotifier(channels)


def _wire_approvals(app: FastAPI, shared: _Shared, signaler: ApprovalSignaler) -> None:
    approvals = SqlApprovalRepository(shared.engine)
    app.include_router(
        build_approvals_router(
            ApprovalsDeps(
                approvals=approvals,
                create=CreateApproval(
                    repository=approvals, clock=_utc_now, notifier=shared.notifier
                ),
                decide=DecideApproval(repository=approvals, clock=_utc_now, signaler=signaler),
                expire=ExpireApproval(repository=approvals, clock=_utc_now),
            )
        )
    )


def _wire_auth(app: FastAPI, shared: _Shared) -> None:
    settings, engine, keyring = shared.settings, shared.engine, shared.keyring
    notifier, issuer = shared.notifier, shared.issuer
    passwords = Argon2Passwords()
    users = SqlUserRepository(engine)
    audit = MeteredAuditLog(SqlAuditLog(engine, _utc_now))
    gate = AttemptGate(attempts=SqlLoginAttempts(engine), audit=audit, clock=_utc_now)
    second_factor = _second_factor(settings, engine)
    login = Login(
        users=users,
        refresh_tokens=SqlRefreshTokenRepository(engine),
        audit=audit,
        passwords=passwords,
        issuer=issuer,
        clock=_utc_now,
        gate=gate,
        second_factor=second_factor,
        notifier=notifier,
        policy=LoginPolicy(
            refresh_ttl_seconds=settings.refresh_ttl_seconds,
            # A hash of a random password nobody knows: checking it costs as much as a real one.
            dummy_hash=_dummy_hash(passwords),
            mfa_required=settings.mfa_required,
        ),
    )
    refresh_tokens = SqlRefreshTokenRepository(engine)
    refresh = RefreshSession(
        users=users,
        refresh_tokens=refresh_tokens,
        audit=audit,
        notifier=notifier,
        issuer=issuer,
        clock=_utc_now,
        refresh_ttl_seconds=settings.refresh_ttl_seconds,
        devices=second_factor.devices,
        mfa_required=settings.mfa_required,
    )
    logout = Logout(refresh_tokens=refresh_tokens, clock=_utc_now)
    logout_all = LogoutAll(users=users, refresh_tokens=refresh_tokens, audit=audit, clock=_utc_now)
    # LEARN: core tự verify token bằng khoá của chính nó, không gọi JWKS của mình qua HTTP.
    install_auth(app, keys=StaticKeySource(static_key_source_keys(keyring)), issuer=settings.issuer)
    app.include_router(
        build_auth_router(
            login=login,
            refresh=refresh,
            logout=logout,
            logout_all=logout_all,
            cookies=CookiePolicy(
                public_origin=settings.public_origin, max_age=settings.refresh_ttl_seconds
            ),
        )
    )
    app.include_router(
        build_token_router(
            issue=IssueServiceToken(
                clients=SqlServiceClientRepository(engine),
                passwords=passwords,
                issuer=issuer,
                audit=audit,
                notifier=notifier,
                dummy_hash=login.policy.dummy_hash,
            )
        )
    )
    app.include_router(build_me_router(users=users))
    reauthenticate = Reauthenticate(
        users=users,
        passwords=passwords,
        gate=gate,
        second_factor=second_factor,
        notifier=notifier,
    )
    app.include_router(build_mfa_router(_mfa_deps(settings, reauthenticate, notifier)))
    app.include_router(
        build_wellknown_router(
            keyring=keyring, issuer=settings.issuer, internal_url=settings.internal_url
        )
    )


def _second_factor(settings: CoreSettings, engine: AsyncEngine) -> SecondFactor:
    cipher = MfaCipher(settings.mfa_key.get_secret_value() if settings.mfa_key else None)
    return SecondFactor(
        devices=SqlMfaRepository(engine, cipher),
        otp=TotpCodes(settings.public_host),
        clock=_utc_now,
    )


def _mfa_deps(
    settings: CoreSettings, reauthenticate: Reauthenticate, notifier: Notifier
) -> MfaDeps:
    gate = reauthenticate.gate
    devices, otp = reauthenticate.second_factor.devices, reauthenticate.second_factor.otp
    return MfaDeps(
        devices=devices,
        reauthenticate=reauthenticate,
        start=StartDevice(devices=devices, otp=otp, clock=_utc_now, audit=gate.audit),
        confirm=ConfirmDevice(devices=devices, otp=otp, gate=gate, notifier=notifier),
        recovery=IssueRecoveryCodes(devices=devices, gate=gate, notifier=notifier),
        required=settings.mfa_required,
    )


def _dummy_hash(passwords: Argon2Passwords) -> str:
    return passwords.hash_blocking(secrets.token_urlsafe(DUMMY_PASSWORD_BYTES))
