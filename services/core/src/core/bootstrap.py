"""Composition root: the only place that builds concrete objects and wires them together."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.audit import SqlAuditLog
from core.adapters.db.login_attempts import SqlLoginAttempts
from core.adapters.db.refresh_tokens import SqlRefreshTokenRepository
from core.adapters.db.service_clients import SqlServiceClientRepository
from core.adapters.db.users import SqlUserRepository
from core.adapters.http.auth import CookiePolicy, build_auth_router, install_auth_problems
from core.adapters.http.me import build_me_router
from core.adapters.http.registry import build_registry_router
from core.adapters.http.token import build_token_router, install_token_problems
from core.adapters.http.wellknown import build_wellknown_router
from core.adapters.keys.issuer import RsaAccessTokenIssuer
from core.adapters.keys.keyring import load_keyring, static_key_source_keys
from core.adapters.notify.log import LogNotifier
from core.adapters.passwords import Argon2Passwords
from core.adapters.registry.file import load_registry
from core.adapters.registry.manifests import HttpManifestFetcher
from core.application.client_credentials import IssueServiceToken
from core.application.login import Login, LoginPolicy
from core.application.ports import ManifestFetcher, Notifier
from core.application.refresh import Logout, LogoutAll, RefreshSession
from core.application.registry import GetRegistry
from core.settings import CoreSettings
from hub_common.auth import StaticKeySource, install_auth
from hub_common.db import DatabaseSettings, create_database_engine, database_check
from hub_common.log import configure_logging
from hub_common.web import ProblemSpec, RequestIdMiddleware, install_problem_handlers
from hub_common.web.health import health_router

DUMMY_PASSWORD_BYTES = 16

# LEARN: `not-ready` của /health/ready nay do hub_common.web.health trả trực tiếp (P3 Task 1).
PROBLEMS: dict[type[Exception], ProblemSpec] = {}


def create_app(
    settings: CoreSettings | None = None,
    database: DatabaseSettings | None = None,
    notifier: Notifier | None = None,
    manifest_fetcher: ManifestFetcher | None = None,
) -> FastAPI:
    """Build the FastAPI app; uvicorn calls this with `--factory`.

    Args:
        settings: Service settings; read from `HUB_CORE_*` when omitted.
        database: Database settings; read from `HUB_DB_*` when omitted.
        notifier: Where security alerts go; logs them when omitted (Telegram arrives in P3).
        manifest_fetcher: Reads service manifests; HTTP with a 2 s timeout when omitted.

    Returns:
        The app. Its engine is in `app.state.engine` and is disposed on shutdown.
    """
    # WATCH: BaseSettings() đọc env; thiếu biến bắt buộc thì ValidationError ngay ở đây.
    settings = settings or CoreSettings()
    database = database or DatabaseSettings()
    configure_logging(level=settings.log_level)
    # LEARN: engine tạo ngay (nó chỉ kết nối khi dùng lần đầu) để test không cần chạy lifespan;
    # lifespan chỉ lo phần dọn dẹp.
    engine = create_database_engine(database)

    # LEARN: một AsyncClient dùng chung (connection pool); đóng khi tắt service.
    http_client = httpx.AsyncClient()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await http_client.aclose()
        await engine.dispose()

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
    _wire_auth(app, settings, engine, notifier or LogNotifier())
    entries = load_registry(settings.registry_file) if settings.registry_file else ()
    fetcher = manifest_fetcher or HttpManifestFetcher(http_client)
    registry = GetRegistry(entries=entries, fetcher=fetcher)
    app.include_router(build_registry_router(registry=registry))
    return app


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _wire_auth(
    app: FastAPI, settings: CoreSettings, engine: AsyncEngine, notifier: Notifier
) -> None:
    # WATCH: thư mục khoá rỗng thì load_keyring ném lỗi ngay ở đây: dừng khi khởi động còn hơn
    # chạy được nhưng không ký được token.
    keyring = load_keyring(settings.keys_dir)
    passwords = Argon2Passwords()
    users = SqlUserRepository(engine)
    login = Login(
        users=users,
        refresh_tokens=SqlRefreshTokenRepository(engine),
        audit=SqlAuditLog(engine, _utc_now),
        passwords=passwords,
        issuer=RsaAccessTokenIssuer(keyring, issuer=settings.issuer, clock=_utc_now),
        clock=_utc_now,
        attempts=SqlLoginAttempts(engine),
        notifier=notifier,
        policy=LoginPolicy(
            refresh_ttl_seconds=settings.refresh_ttl_seconds,
            # A hash of a random password nobody knows: checking it costs as much as a real one.
            dummy_hash=_dummy_hash(passwords),
        ),
    )
    refresh_tokens = SqlRefreshTokenRepository(engine)
    audit = SqlAuditLog(engine, _utc_now)
    issuer = RsaAccessTokenIssuer(keyring, issuer=settings.issuer, clock=_utc_now)
    refresh = RefreshSession(
        users=users,
        refresh_tokens=refresh_tokens,
        audit=audit,
        notifier=notifier,
        issuer=issuer,
        clock=_utc_now,
        refresh_ttl_seconds=settings.refresh_ttl_seconds,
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
    app.include_router(
        build_wellknown_router(
            keyring=keyring, issuer=settings.issuer, internal_url=settings.internal_url
        )
    )


def _dummy_hash(passwords: Argon2Passwords) -> str:
    return passwords.hash_blocking(secrets.token_urlsafe(DUMMY_PASSWORD_BYTES))
