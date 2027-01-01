#!/usr/bin/env python3
"""Install the releases of the Hub on this server and go back when one fails (ADR-021).

Runs on the server with its own Python (3.12 or later) and nothing but the standard library. It
calls `docker`, `sops` and `hub_backup.py`, which lives in the same folder.

A timer runs `run` every two minutes. The first half of this file decides what to do and never
touches the server itself; `DockerHost` in the second half does the work.
"""

import argparse
import contextlib
import enum
import fcntl
import http.client
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import IO, Any, Final, Protocol

import hub_backup

STATE: Final = "state.json"
SHORT: Final = 7  # characters of a commit in a message, as git shows it
TRIES: Final = 2  # one power loss is bad luck, two in the same release are its fault
RETRY_SECONDS: Final = 1800  # after a failed backup: a dump every two minutes would hurt
TELL_AFTER_SECONDS: Final = 1800  # a registry that is away for a moment is not worth a message
LOCK_POLL_SECONDS: Final = 1
MESSAGE_CHARACTERS: Final = 200


class DeployError(Exception):
    """A step did not work. The message never holds a secret."""


class LockedError(DeployError):
    """Another command holds the lock. It gives the lock back by itself, so trying again helps."""


class Outcome(enum.Enum):
    INSTALLED = "installed"
    UP_TO_DATE = "nothing new"
    PAUSED = "updates are paused"
    SKIPPED = "the newest release is marked as failed, waiting for another one"
    WAITING = "waiting before the next try"
    RESTORED = "the current release was started again"
    POSTPONED = "nothing was changed, the next run tries again"
    WENT_BACK = "failed, the release before it runs again"
    FAILED = "failed, and there is no earlier release to go back to"
    BROKEN = "the current release does not come up"
    MAINTENANCE = "maintenance, nothing is installed or started"
    NOT_READY = "the current release does not come up, maintenance goes on: `reinstall` again"
    OPENED = "maintenance is over, the timer installs the newest release after a backup"


GOOD: Final = frozenset(
    {
        *(Outcome.INSTALLED, Outcome.UP_TO_DATE, Outcome.PAUSED),
        *(Outcome.SKIPPED, Outcome.WAITING, Outcome.RESTORED),
        *(Outcome.MAINTENANCE, Outcome.OPENED),
    }
)
IDLE: Final = frozenset({Outcome.UP_TO_DATE, Outcome.SKIPPED, Outcome.WAITING})


# --- what a release is, and what this server remembers ---------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class Release:
    commit: str
    digest: str  # of the release image itself
    images: Mapping[str, str]  # name -> reference with a digest


@dataclass(frozen=True, slots=True, kw_only=True)
class Attempt:
    """A change that was begun. Still there at the next run: the server went down in between."""

    commit: str
    digest: str
    kind: str  # "deploy", "rollback" (no migration) or "restore" (the current release again)
    tries: int = 1


@dataclass(frozen=True, slots=True, kw_only=True)
class Trouble:
    """A problem met before anything was changed, so the next runs can try again."""

    key: str
    since: float
    last: float
    told: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class State:
    """Commits, except for `installed`: commit -> digest of the release image that ran here."""

    current: str | None = None
    previous: str | None = None
    failed: frozenset[str] = frozenset()  # never installed by themselves
    paused: bool = False
    installed: Mapping[str, str] = field(default_factory=dict)
    fresh: bool = False  # the data volume was made here, nothing was installed or restored since
    attempt: Attempt | None = None
    trouble: Trouble | None = None


@dataclass(frozen=True, slots=True)
class StateStore:
    path: Path

    def load(self) -> State:
        """The saved state, or an empty one on a new server.

        Raises:
            DeployError: the file is there but cannot be trusted.
        """
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return State()
        except (OSError, ValueError) as err:
            message = f"cannot read {self.path}: {err}"
            raise DeployError(message) from err
        try:
            return _parse_state(document)
        except (TypeError, KeyError, ValueError, AttributeError) as err:
            message = f"{self.path} is damaged, see docs/runbooks/deploy-staging.md"
            raise DeployError(message) from err

    def save(self, state: State) -> None:
        save_json(self.path, asdict(state) | {"failed": sorted(state.failed)})


def save_json(path: Path, document: Mapping[str, object]) -> None:
    """Replace a file that only root reads. After a power loss it is the old one or the new one.

    Raises:
        DeployError: it could not be written.
    """
    # LEARN: ghi file tạm, fsync, rồi os.replace: mất điện lúc nào thì file cũng là bản cũ hoặc bản
    # mới, không bao giờ là nửa file. JAVA≈: Files.move(..., ATOMIC_MOVE).
    part = path.with_name(f".{path.name}.part")
    try:
        with open(part, "w", encoding="utf-8", opener=_private) as out:
            json.dump(document, out, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(part, path)
        sync_directory(path.parent)
    except OSError as err:
        message = f"cannot save {path}: {err.strerror}"
        raise DeployError(message) from err


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def sync_directory(path: Path) -> None:
    """Make new names in a folder survive a power loss."""
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _parse_state(document: Any) -> State:
    values = {**document}
    if "current" not in values:
        message = "current is missing"
        raise KeyError(message)
    attempt, trouble = values.pop("attempt", None), values.pop("trouble", None)
    state = State(
        **values | {"failed": frozenset(values.get("failed", ()))},
        attempt=Attempt(**attempt) if attempt else None,
        trouble=Trouble(**trouble) if trouble else None,
    )
    commits = [commit for commit in (state.current, state.previous) if commit is not None]
    names = [*commits, *state.failed, *state.installed, *state.installed.values()]
    if not all(isinstance(name, str) for name in names) or type(state.paused) is not bool:
        message = "wrong type"
        raise TypeError(message)
    if any(commit not in state.installed for commit in commits):
        message = "a release without a digest"
        raise ValueError(message)
    return state


class Host(Protocol):
    """The server. A step that does not work raises `DeployError`."""

    def latest(self) -> Release:
        """The release that staging should run now."""

    def load(self, commit: str, digest: str) -> Release:
        """A release that ran here before, exactly as it was."""

    def pull(self, release: Release) -> None:
        """Get every image that is not on the server yet."""

    def decrypt(self, release: Release) -> None:
        """Put the secrets of this very release into memory."""

    def prepared(self, commit: str, digest: str) -> bool:
        """Whether the secrets of a release are in memory: a reboot removes them."""

    def has_data(self) -> bool:
        """Whether there is a database. Raises when that cannot be told."""

    def has_users(self) -> bool:
        """Whether somebody has an account. Raises when Postgres cannot be asked."""

    def backup(self) -> None: ...

    def migrate(self, release: Release) -> None:
        """Bring the database to the schema of `release`. There is no way back."""

    def start(self, release: Release) -> None:
        """Run `release` instead of whatever runs. Never migrates."""

    def healthy(self, release: Release) -> bool:
        """Whether it answers through the public name and stays up."""

    def check_restore(self) -> None:
        """Raises when the last restore was cut off, or when that cannot be told."""

    def check_schema(self, release: Release) -> None:
        """Raises when the database is older than `release` needs. Newer is fine."""

    def in_maintenance(self) -> bool:
        """Whether the database is being replaced. Raises when that cannot be told."""

    def begin_maintenance(self) -> None:
        """Survives a restart. `hub_backup` sees it as well."""

    def end_maintenance(self) -> None: ...

    def finish_backup(self) -> None:
        """Wait until no backup is being made."""

    def stop_services(self) -> None:
        """Stop everything but Postgres, also after a restart of the server."""

    def notify(self, text: str) -> None:
        """Send a message. Never raises: the deploy matters more."""

    def clean(self, keep: Sequence[tuple[str, str]]) -> None:
        """Remove what belongs to other releases than `keep` (commit, digest). Never raises."""


# --- decisions -------------------------------------------------------------------------------


def update(host: Host, store: StateStore, *, now: float) -> Outcome:
    """One run of the timer: finish or undo what was interrupted, then look for a new release."""
    # Before the state, which may be damaged, and before an attempt or a reboot is looked at.
    if host.in_maintenance():
        # A power loss during `reinstall` left services that Docker starts again by itself.
        host.stop_services()
        return Outcome.MAINTENANCE
    state = store.load()
    if state.attempt is not None and state.attempt.kind != "restore":
        return _finish_interrupted(host, store)
    restored = None
    if state.current is not None and _is_down(state, host):
        restored = _restore(host, store)
        state = store.load()
    if state.paused:
        return restored or Outcome.PAUSED
    outcome = _install_newest(host, store, now=now)
    return restored if restored and outcome in IDLE else outcome


def _install_newest(host: Host, store: StateStore, *, now: float) -> Outcome:
    state = store.load()
    try:
        release = host.latest()
    except DeployError as err:
        return _postpone(host, store, now=now, trouble=("latest", err))
    if release.commit == state.current:
        if state.trouble is not None:
            store.save(replace(state, trouble=None))
        return Outcome.UP_TO_DATE
    if release.commit in state.failed:
        return Outcome.SKIPPED
    if _too_soon(state.trouble, now):
        return Outcome.WAITING
    return deploy(release, host, store, now=now)


def deploy(release: Release, host: Host, store: StateStore, *, now: float) -> Outcome:
    """Install a release. Until the backup is made nothing that runs is touched."""
    state = store.load()
    step = "pull"
    try:
        host.pull(release)
        step = "decrypt"
        host.decrypt(release)
        step = "backup"
        fresh = _protect_data(state, host)
    except DeployError as err:
        return _postpone(host, store, now=now, trouble=(f"{step} {_short(release.commit)}", err))
    # From here on a power loss leaves this record, and the next run knows what was going on.
    attempt = Attempt(commit=release.commit, digest=release.digest, kind="deploy")
    store.save(replace(state, attempt=attempt, fresh=fresh, trouble=None))
    return _conclude(host, store, _switch(release, host, migrate=True))


def rollback(host: Host, store: StateStore, *, to: str = "") -> Outcome:
    """Go to a release that ran here before and stop updating. Changes images, never the schema."""
    if host.in_maintenance():
        message = "the server is in maintenance, end it with `reinstall` first"
        raise DeployError(message)
    state = store.load()
    commit = _rollback_target(state, to)
    digest = state.installed[commit]
    release = host.load(commit, digest)
    host.pull(release)
    host.decrypt(release)
    # WATCH: tạm dừng trước khi đổi gì. Dừng sau mà mất điện giữa chừng thì 2 phút sau bản lỗi
    # lại lên.
    attempt = Attempt(commit=commit, digest=digest, kind="rollback")
    failed = state.failed | ({state.attempt.commit} - {state.current} if state.attempt else set())
    store.save(replace(state, attempt=attempt, paused=True, failed=failed))
    return _conclude(host, store, _switch(release, host, migrate=False))


def _rollback_target(state: State, to: str) -> str:
    if to:
        found = [commit for commit in state.installed if commit.startswith(to)]
        if len(found) != 1:
            message = f"{to} never ran here, or is not precise enough"
            raise DeployError(message)
        target = found[0]
    elif state.attempt and state.attempt.kind != "restore" and state.current:
        target = state.current  # a deploy was interrupted: what ran before it is the way out
    elif state.previous is None:
        message = "there is no earlier release"
        raise DeployError(message)
    elif state.previous in state.failed:
        message = f"{_short(state.previous)} is marked as failed; name a release with to=<commit>"
        raise DeployError(message)
    else:
        target = state.previous
    if target == state.current and state.attempt is None:
        message = f"{_short(target)} runs already"
        raise DeployError(message)
    return target


def pause(store: StateStore) -> None:
    store.save(replace(store.load(), paused=True))


def resume(store: StateStore, *, retry: bool = False) -> None:
    """Update again. With `retry`, releases marked as failed get another chance."""
    state = replace(store.load(), paused=False)
    store.save(replace(state, failed=frozenset(), trouble=None) if retry else state)


def maintain(host: Host) -> None:
    """Close the server for a restore: only Postgres runs, and nothing starts or dumps by itself."""
    # WATCH: ghi cờ TRƯỚC rồi mới chờ và dừng. Backup nào bắt đầu sau cờ thì tự thấy cờ; backup bắt
    # đầu trước thì được chờ. Hỏng hay mất điện giữa chừng thì cờ vẫn còn: chạy lại lệnh này.
    host.begin_maintenance()
    _log("maintenance begins: no deploy and no backup until `reinstall`")
    host.finish_backup()
    host.stop_services()


def reinstall(host: Host, store: StateStore, *, migrate: bool = True) -> Outcome:
    """End the maintenance: bring the database to the current release and start that again.

    `migrate=False` is for a database that is newer than the current release, as after a rollback.
    """
    if not host.in_maintenance():
        message = "the server is not in maintenance"
        raise DeployError(message)
    # Migrations would build empty tables where the data should be, and everything would look fine.
    host.check_restore()
    state = store.load()
    if state.current is None:
        # Not `fresh`: what was restored gets a backup before the first migration touches it.
        opened = replace(state, fresh=False, attempt=None, failed=frozenset(), trouble=None)
        store.save(opened)
        host.end_maintenance()
        return Outcome.OPENED
    if not _reopen(host, state, migrate=migrate):
        with _logged_errors():
            host.stop_services()
        return Outcome.NOT_READY
    # WATCH: cờ gỡ sau cùng. Mất điện ở bất kỳ đâu trước đó thì vẫn đang bảo trì, chạy lại là xong;
    # không cần ghi `attempt`, và timer không bao giờ tự làm tiếp việc này.
    store.save(replace(state, attempt=None, trouble=None))
    host.end_maintenance()
    return Outcome.INSTALLED


def _reopen(host: Host, state: State, *, migrate: bool) -> bool:
    assert state.current is not None
    try:
        release = _get_ready(host, state.current, state.installed[state.current])
        if not migrate:
            host.check_schema(release)
    except DeployError as err:
        _log(str(err))
        return False
    problem = _switch(release, host, migrate=migrate)
    if problem is not None:
        _log(problem)
    return problem is None


def _is_down(state: State, host: Host) -> bool:
    assert state.current is not None
    if state.attempt is not None:  # going back did not work, or was interrupted
        return True
    # The signing keys are mounted from memory: after a reboot the containers miss them.
    return not host.prepared(state.current, state.installed[state.current])


def _too_soon(trouble: Trouble | None, now: float) -> bool:
    return (
        trouble is not None
        and trouble.key.startswith("backup")
        and now - trouble.last < RETRY_SECONDS
    )


def _protect_data(state: State, host: Host) -> bool:
    """Back up, unless there is nothing to lose yet. Returns whether that is so."""
    # WATCH: "chưa có dữ liệu" chỉ được suy từ việc volume không tồn tại, hoặc từ chính Postgres trả
    # lời là chưa có user. Postgres chết hay Docker lỗi phải làm deploy dừng lại, không được coi là
    # máy mới. Lần cài đầu hỏng ở health vẫn để lại `core` đang chạy, và user có thể đã được tạo.
    if not host.has_data():
        if state.current is not None:
            message = "the data volume is gone although a release is installed"
            raise DeployError(message)
        return True
    if state.current is None and state.fresh and not host.has_users():
        return True
    host.backup()
    return False


def _switch(release: Release, host: Host, *, migrate: bool) -> str | None:
    """Make `release` the running one. Returns what went wrong, or nothing."""
    try:
        if migrate:
            host.migrate(release)
        host.start(release)
    except DeployError as err:
        _log(f"{_short(release.commit)}: {err}")
        return "the migration or the start failed" if migrate else "the start failed"
    return None if host.healthy(release) else "it is not healthy"


def _conclude(host: Host, store: StateStore, problem: str | None) -> Outcome:
    """Record the end of `state.attempt`, and go back when it failed."""
    state = store.load()
    attempt = state.attempt
    assert attempt is not None
    if problem is None:
        _record_success(store, state, attempt)
        _clean(host, store.load())
        return Outcome.INSTALLED
    state = replace(state, failed=state.failed | {attempt.commit}, attempt=None)
    name = f"release {_short(attempt.commit)} failed: {problem}"
    if state.current is None:
        store.save(state)
        host.notify(f"❌ {name}. There is no earlier release to go back to.")
        return Outcome.FAILED
    # The marks first: a power loss during the way back must not start the bad release again.
    store.save(replace(state, attempt=_restoring(state)))
    back = _bring_back(host, store)
    if back is not None:
        host.notify(f"🔥 {name}. Going back to {_short(state.current)} failed too: {back}.")
        return Outcome.BROKEN
    host.notify(f"❌ {name}. {_short(state.current)} runs again.")
    return Outcome.WENT_BACK


def _record_success(store: StateStore, state: State, attempt: Attempt) -> None:
    left = state.current if state.current != attempt.commit else None
    by_hand = attempt.kind == "rollback"
    # Left by hand: whoever did that does not want it back as soon as updates are resumed.
    failed = state.failed | {left} if by_hand and left else state.failed
    store.save(
        replace(
            state,
            current=attempt.commit,
            previous=left or state.previous,
            failed=failed - {attempt.commit},
            installed={**state.installed, attempt.commit: attempt.digest},
            fresh=False,
            attempt=None,
            trouble=None,
        )
    )


def _clean(host: Host, state: State) -> None:
    kept = [commit for commit in (state.current, state.previous) if commit is not None]
    host.clean([(commit, state.installed[commit]) for commit in kept])


def _finish_interrupted(host: Host, store: StateStore) -> Outcome:
    state = store.load()
    attempt = state.attempt
    assert attempt is not None
    _log(f"the {attempt.kind} of {_short(attempt.commit)} was interrupted")
    if attempt.tries >= TRIES:
        return _conclude(host, store, "the server went down each time it was started")
    store.save(replace(state, attempt=replace(attempt, tries=attempt.tries + 1)))
    # No second backup: the record exists because the first one was made, and Postgres itself may
    # be what was being replaced.
    try:
        release = _get_ready(host, attempt.commit, attempt.digest)
    except DeployError as err:
        _log(str(err))
        return _conclude(host, store, "it cannot be prepared again")
    return _conclude(host, store, _switch(release, host, migrate=attempt.kind == "deploy"))


def _get_ready(host: Host, commit: str, digest: str) -> Release:
    release = host.load(commit, digest)
    host.pull(release)
    host.decrypt(release)
    return release


def _restoring(state: State) -> Attempt:
    assert state.current is not None
    return Attempt(commit=state.current, digest=state.installed[state.current], kind="restore")


def _bring_back(host: Host, store: StateStore) -> str | None:
    """Start the current release again. Returns what went wrong, or nothing."""
    state = store.load()
    assert state.current is not None
    try:
        release = _get_ready(host, state.current, state.installed[state.current])
    except DeployError as err:
        _log(str(err))
        return "it cannot be prepared"
    problem = _switch(release, host, migrate=False)
    if problem is None:
        store.save(replace(state, attempt=None))
    return problem


def _restore(host: Host, store: StateStore) -> Outcome:
    """After a reboot, or when going back did not work the last time."""
    state = store.load()
    known = state.attempt is not None
    store.save(replace(state, attempt=_restoring(state)))
    problem = _bring_back(host, store)
    name = f"release {_short(state.current or '')}"
    if problem is None:
        if known:
            host.notify(f"✅ {name} runs again.")
        return Outcome.RESTORED
    if not known:
        host.notify(f"🔥 {name} did not come up after a restart: {problem}.")
    return Outcome.BROKEN


def _postpone(
    host: Host, store: StateStore, *, now: float, trouble: tuple[str, DeployError]
) -> Outcome:
    """Nothing was changed: remember the problem, and tell about it once."""
    key, error = trouble
    _log(f"{key}: {error}")
    state = store.load()
    same = state.trouble if state.trouble and state.trouble.key == key else None
    since = same.since if same else now
    waits = key.startswith(("latest", "pull")) and now - since < TELL_AFTER_SECONDS
    told = same is not None and same.told
    if not told and not waits:
        host.notify(f"⚠️ no update is possible ({key}): {_first_line(error)}")
        told = True
    store.save(replace(state, trouble=Trouble(key=key, since=since, last=now, told=told)))
    return Outcome.POSTPONED


def _short(commit: str) -> str:
    return commit[:SHORT]


def _first_line(error: DeployError) -> str:
    """Short enough for a message; the journal has the rest."""
    return (str(error).splitlines() or [""])[0][:MESSAGE_CHARACTERS]


@contextlib.contextmanager
def _logged_errors() -> Iterator[None]:
    """For a step on the way out of a failure that was reported already."""
    try:
        yield
    except DeployError as err:
        _log(str(err))


def _log(text: str) -> None:
    try:
        sys.stderr.write(f"hub-deploy: {text}\n")
        sys.stderr.flush()
    except OSError:  # the SSH connection of a rollback is gone; the rollback goes on
        _go_quiet()


@contextlib.contextmanager
def exclusive(
    directory: Path, *, wait: float, sleep: Callable[[float], None] = time.sleep
) -> Iterator[None]:
    """One deploy at a time: the timer and a command typed by hand may meet.

    Raises:
        LockedError: another one still runs after `wait` seconds.
        DeployError: the lock itself cannot be used.
    """
    try:
        directory.mkdir(parents=True, exist_ok=True)
        lock = (directory / "deploy.lock").open("w")
    except OSError as err:
        message = f"cannot use {directory}: {err.strerror}"
        raise DeployError(message) from err
    # LEARN: flock gắn với file đang mở, nên tiến trình chết thì kernel tự nhả khoá. File đánh dấu
    # kiểu "deploy.running" thì mất điện một lần là kẹt mãi.
    with lock:
        waited = 0.0
        while not _locked(lock):
            if waited >= wait:
                message = "another deploy or a restart is running, try again when it is done"
                raise LockedError(message)
            sleep(LOCK_POLL_SECONDS)
            waited += LOCK_POLL_SECONDS
        yield


def _locked(lock: IO[str]) -> bool:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


# --- the server ------------------------------------------------------------------------------

COMMIT: Final = re.compile(r"[0-9a-f]{40}")
DIGEST: Final = re.compile(r"sha256:[0-9a-f]{64}")
PULLED: Final = re.compile(r"^Digest: (sha256:[0-9a-f]{64})$", re.MULTILINE)
PINNED: Final = re.compile(r"[^\s@$]+@sha256:[0-9a-f]{64}")
IMAGE_NAME: Final = re.compile(r"[a-z][a-z0-9-]*")
RELEASE_IMAGE: Final = re.compile(r"(?P<prefix>[^\s@]+)-release:[\w.-]+")
VARIABLE: Final = re.compile(r"HUB_[A-Z0-9_]+")
# A name in the encrypted file; the names are readable without the key.
SECRET_NAME: Final = re.compile(r"^\s+(HUB_[A-Z0-9_]+): ENC\[", re.MULTILINE)
KEY_ID: Final = re.compile(r"[A-Za-z0-9_-]+")
# Inside single quotes Compose reads \\ and \' as pairs: a backslash left over would eat the quote.
UNQUOTABLE: Final = re.compile(r"(?<!\\)(?:\\\\)*\\(?:'|\Z)")

# The contract with the files of a release, see docs/notes/p6/task-06-deploy.md.
COMPOSE_FILES: Final = ("compose/compose.yaml", "compose/staging.yaml")
PUBLIC_ENV: Final = "compose/staging.env"
SECRETS_FILE: Final = "secrets/staging.enc.yaml"
RULES_FILE: Final = "staging.json"
KEYS_VARIABLE: Final = "HUB_CORE_KEYS_HOST_DIR"
STEP_LABEL: Final = "hub.deploy.step"
STEPS: Final = ("migrate", "setup")
# On a service that stops when somebody else's server is away: it must not decide about a release.
OPTIONAL_LABEL: Final = "hub.deploy.optional"
# `<revision before> -> <revision>[ (head)], <title>`, from `alembic history`.
REVISION: Final = re.compile(r"^\S.* -> (\w+)( \(head\))?,", re.MULTILINE)
ACCOUNTS_TABLE: Final = "core.users"
# WATCH: chỉ dùng cho câu hỏi về catalog (`pg_database`, `to_regclass`). Role service là chủ schema
# của nó, nên thay được bảng bằng view có gọi hàm, và hàm đó chạy bằng quyền của người ĐỌC.
SUPERUSER: Final = "postgres"
POSTGRES: Final = "postgres"
CORE: Final = "core"

MANIFEST_VERSION: Final = 1
COMMAND_SECONDS: Final = 120
PULL_SECONDS: Final = 1800
JOB_SECONDS: Final = 1800
BACKUP_SECONDS: Final = 7200
UP_SECONDS: Final = 300
HEALTH_REQUEST_SECONDS: Final = 10
POSTGRES_START_SECONDS: float = 90
HEALTH_POLL_SECONDS: float = 3
REDACT_FROM: Final = 6  # shorter values would hide half of every message
ERROR_LINES: Final = 20
# Nothing else of our environment reaches Compose: a stray HUB_* would win over the env files.
PASSED_ON: Final = ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT")


def parse_manifest(text: str, *, digest: str, prefix: str) -> Release:
    """The release described by `text`, if it is exactly what CI writes.

    Raises:
        DeployError: something is missing, unknown, not a digest, or from another registry.
    """
    try:
        document = json.loads(text)
        version, commit, images = document["version"], document["commit"], document["images"]
        exact = (
            document.keys() == {"version", "commit", "images"}
            and type(version) is int
            and version == MANIFEST_VERSION
            and COMMIT.fullmatch(commit) is not None
            and DIGEST.fullmatch(digest) is not None
            and bool(images)
            and all(_is_ours(name, reference, prefix) for name, reference in images.items())
        )
    except (ValueError, KeyError, TypeError, AttributeError) as err:
        message = "the manifest of the release is not readable"
        raise DeployError(message) from err
    if not exact:
        message = "the manifest of the release has something missing, unknown or not pinned"
        raise DeployError(message)
    return Release(commit=commit, digest=digest, images=images)


def _is_ours(name: str, reference: str, prefix: str) -> bool:
    start = f"{prefix}-{name}@"
    return (
        IMAGE_NAME.fullmatch(name) is not None
        and reference.startswith(start)
        and DIGEST.fullmatch(reference.removeprefix(start)) is not None
    )


def env_line(name: str, value: str) -> str:
    """One line of a Compose env file. Single quotes: Compose must not replace a `$` in it."""
    if not VARIABLE.fullmatch(name):
        message = "a variable has a name that is not HUB_*"
        raise DeployError(message)
    if UNQUOTABLE.search(value) or "\0" in value:
        message = f"{name}: an env file cannot hold a backslash before a quote or at the end"
        raise DeployError(message)
    quoted = value.replace("'", "\\'")
    return f"{name}='{quoted}'\n"


def image_variable(name: str) -> str:
    return f"HUB_IMAGE_{name.replace('-', '_').upper()}"


@dataclass(frozen=True, slots=True, kw_only=True)
class Secrets:
    """The decrypted file (docs/notes/p6/task-04-secrets.md)."""

    env: Mapping[str, str] = field(repr=False)
    signing_keys: Mapping[str, str] = field(repr=False)

    @classmethod
    def parse(cls, text: str) -> "Secrets":
        try:
            document = json.loads(text)
            env, keys = document["env"], document["core_signing_keys"]
            values = [*env.values(), *keys.values()]
            reserved = [name for name in env if name.startswith("HUB_IMAGE_")]
            exact = (
                bool(env and keys)
                and all(isinstance(value, str) and value for value in values)
                and all(KEY_ID.fullmatch(kid) for kid in keys)
                and not reserved
                and KEYS_VARIABLE not in env
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            exact = False
        if not exact:
            # WATCH: `from None`: lỗi của json giữ nguyên cả văn bản rõ trong thuộc tính `doc`.
            message = "the decrypted secrets do not have the expected shape"
            raise DeployError(message) from None
        return cls(env=env, signing_keys=keys)

    @property
    def values(self) -> list[str]:
        return [*self.env.values(), *self.signing_keys.values()]


@dataclass(frozen=True, slots=True, kw_only=True)
class ServiceClient:
    client_id: str
    secret_env: str
    scopes: Sequence[str]


@dataclass(frozen=True, slots=True, kw_only=True)
class Rules:
    """`deploy/staging.json`: what a release wants done and checked besides its Compose files."""

    health: tuple[tuple[str, int], ...]  # path below the public name, expected status
    service_clients: tuple[ServiceClient, ...]

    @classmethod
    def parse(cls, text: str) -> "Rules":
        try:
            document = json.loads(text)
            rules = cls(
                health=tuple(
                    (str(item["path"]), int(item["status"])) for item in document["health"]
                ),
                service_clients=tuple(
                    ServiceClient(**item) for item in document["service_clients"]
                ),
            )
        except (ValueError, KeyError, TypeError) as err:
            message = f"{RULES_FILE} of the release is not readable"
            raise DeployError(message) from err
        if not rules.health:
            message = f"{RULES_FILE} names nothing to check"
            raise DeployError(message)
        return rules


@dataclass(frozen=True, slots=True, kw_only=True)
class Services:
    """The Compose services of a release, by when they run."""

    jobs: Mapping[str, tuple[str, ...]]  # step -> jobs
    first: tuple[str, ...]
    after_setup: tuple[str, ...]  # they need a `setup` job to have run
    optional: tuple[str, ...]  # started last, and not waited for

    @classmethod
    def parse(cls, text: str) -> "Services":
        """Sort the output of `docker compose config --format json`."""
        services = json.loads(text)["services"]
        steps = {
            name: (service.get("labels") or {}).get(STEP_LABEL)
            for name, service in services.items()
            if service.get("restart") == "no"
        }
        if wrong := sorted(name for name, step in steps.items() if step not in STEPS):
            message = (
                f"{', '.join(wrong)}: a job needs the label {STEP_LABEL}: {' or '.join(STEPS)}"
            )
            raise DeployError(message)
        jobs = {step: tuple(sorted(n for n, s in steps.items() if s == step)) for step in STEPS}
        optional = tuple(
            sorted(
                name
                for name, service in services.items()
                if (service.get("labels") or {}).get(OPTIONAL_LABEL) == "true"
            )
        )
        lasting = sorted(services.keys() - steps.keys() - {*optional})
        later = tuple(
            name
            for name in lasting
            if set(services[name].get("depends_on") or {}) & {*jobs["setup"]}
        )
        first = tuple(name for name in lasting if name not in later)
        return cls(jobs=jobs, first=first, after_setup=later, optional=optional)


@dataclass(frozen=True, slots=True, kw_only=True)
class Config:
    """`/etc/hub/deploy.toml`. Every key is optional."""

    release: str = "ghcr.io/khanhnguyen1410/personal-hub-release:staging"
    origin: str = "https://staging.ndk-studio.tech"
    state_dir: str = "/var/lib/hub"
    run_dir: str = "/run/hub"  # must be memory: the decrypted secrets are written here
    age_key_file: str = "/etc/hub/age.key"
    backup_config: str = "/etc/hub/backup.toml"  # also names the Compose project and the bot
    key_owner: int = 10001  # the user inside the `core` container
    health_timeout: int = 300
    settle_seconds: int = 30


DEFAULT_CONFIG: Final = Path("/etc/hub/deploy.toml")


def load_config(path: Path | None) -> Config:
    """Read the config. The default file may be absent, one that was asked for may not."""
    if path is None and not DEFAULT_CONFIG.exists():
        return Config()
    path = path or DEFAULT_CONFIG
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        message = f"cannot read {path}: {err}"
        raise DeployError(message) from err
    defaults = asdict(Config())
    wrong = [
        name
        for name, value in values.items()
        if name not in defaults or type(value) is not type(defaults[name])
    ]
    config = Config(**values) if not wrong else Config()
    if not RELEASE_IMAGE.fullmatch(config.release):
        wrong.append("release")
    if not re.fullmatch(r"https?://[^\s/]+", config.origin):
        wrong.append("origin")
    if wrong:
        message = f"{path}: wrong setting: {', '.join(wrong)}"
        raise DeployError(message)
    return config


def owner_of(table: str) -> str:
    """The role that owns `<schema>.<name>` (provision-db.sh: a service owns its schema)."""
    return f"{table.partition('.')[0]}_svc"


@dataclass(frozen=True, slots=True, kw_only=True)
class DockerHost:
    """This server: one Compose project, run from the files of whichever release is current."""

    config: Config
    backup_settings: hub_backup.Config
    _secrets: dict[str, Secrets] = field(default_factory=dict, repr=False)
    _written: set[str] = field(default_factory=set)  # folders in memory this run has made

    @classmethod
    def from_config(cls, config: Config) -> "DockerHost":
        with _backup_errors():
            settings = hub_backup.load_config(Path(config.backup_config))
        return cls(config=config, backup_settings=settings)

    @property
    def project(self) -> str:
        return self.backup_settings.project

    # Each release keeps its own files and its own secrets, so going back brings both back.

    def files(self, release: Release) -> Path:
        return Path(self.config.state_dir) / "releases" / _folder(release.commit, release.digest)

    def memory(self, release: Release) -> Path:
        return Path(self.config.run_dir) / _folder(release.commit, release.digest)

    # --- reading a release

    def latest(self) -> Release:
        output = self._run(["docker", "pull", self.config.release], timeout=PULL_SECONDS)
        found = PULLED.search(output)
        if found is None:
            message = f"no digest for {self.config.release}"
            raise DeployError(message)
        # WATCH: từ đây chỉ dùng digest. Tag `staging` có thể dời sang bản khác giữa lúc deploy.
        digest = found[1]
        for folder in Path(self.config.state_dir).glob(f"releases/*-{_digest_part(digest)}"):
            return self._read(folder, digest)
        return self._fetch(digest)

    def load(self, commit: str, digest: str) -> Release:
        folder = Path(self.config.state_dir) / "releases" / _folder(commit, digest)
        release = self._read(folder, digest) if folder.is_dir() else self._fetch(digest)
        if release.commit != commit:
            message = f"the release {digest} is of another commit than {commit}"
            raise DeployError(message)
        return release

    @property
    def _prefix(self) -> str:
        found = RELEASE_IMAGE.fullmatch(self.config.release)
        assert found is not None
        return found["prefix"]

    def _read(self, folder: Path, digest: str) -> Release:
        try:
            text = (folder / "manifest.json").read_text(encoding="utf-8")
        except (OSError, ValueError) as err:
            message = f"cannot read the release in {folder}"
            raise DeployError(message) from err
        return parse_manifest(text, digest=digest, prefix=self._prefix)

    def _fetch(self, digest: str) -> Release:
        """Copy the files out of a release image. It holds no program, so it is never run."""
        image = f"{self._prefix}-release@{digest}"
        self._ensure_image(image)
        part = Path(self.config.state_dir) / "releases" / ".part"
        with _file_errors("cannot store the release"):
            _remove_tree(part)
            part.mkdir(parents=True)
            # An image without a command needs one to become a container; it is never started.
            container = self._run(["docker", "create", image, "none"]).strip()
            try:
                for name in ("manifest.json", "deploy"):
                    self._run(["docker", "cp", f"{container}:/{name}", str(part / name)])
            finally:
                self._run(["docker", "rm", container])
            release = self._read(part, digest)
            os.sync()  # the content must be on the disk before the name that promises it
            _remove_tree(self.files(release))
            part.rename(self.files(release))
        return release

    def _ensure_image(self, image: str) -> None:
        # By digest, so what is here already is the right one. A rollback needs no registry.
        try:
            self._run(["docker", "image", "inspect", image])
        except DeployError:
            self._run(["docker", "pull", "--quiet", image], timeout=PULL_SECONDS)

    # --- the steps

    def pull(self, release: Release) -> None:
        listed = self._compose(
            release, "config", "--images", placeholders=self._placeholders(release)
        )
        wanted = {line.strip() for line in listed.splitlines()}
        if loose := sorted(image for image in wanted if not PINNED.fullmatch(image)):
            message = f"not pinned by digest: {', '.join(loose)}"
            raise DeployError(message)
        for image in sorted(wanted):
            self._ensure_image(image)

    def _placeholders(self, release: Release) -> dict[str, str]:
        """Enough for Compose to list the images before anything is decrypted."""
        with _file_errors("cannot read the encrypted secrets"):
            encrypted = (self.files(release) / "deploy" / SECRETS_FILE).read_text(encoding="utf-8")
        images = {image_variable(name): image for name, image in release.images.items()}
        names = [*SECRET_NAME.findall(encrypted), KEYS_VARIABLE]
        return dict.fromkeys(names, "/placeholder") | images

    def prepared(self, commit: str, digest: str) -> bool:
        # WATCH: chỉ thấy thư mục là chưa đủ. Sau khi máy khởi động lại, Docker bật container cũ
        # trước và tự tạo thư mục rỗng cho mount bị thiếu.
        return (Path(self.config.run_dir) / _folder(commit, digest) / "env").is_file()

    def decrypt(self, release: Release) -> None:
        source = self.files(release) / "deploy" / SECRETS_FILE
        clear = self._run(
            ["sops", "decrypt", "--output-type", "json", str(source)],
            extra={"SOPS_AGE_KEY_FILE": self.config.age_key_file},
        )
        secrets = Secrets.parse(clear)
        self._secrets[_folder(release.commit, release.digest)] = secrets
        # WATCH: thư mục khoá đang được mount vào `core`. Thay nó bằng thư mục mới thì container vẫn
        # giữ inode cũ, đã rỗng. Nội dung của một bản phát hành không đổi nên chỉ ghi một lần.
        if self.prepared(release.commit, release.digest):
            return
        final = self.memory(release)
        part = final.with_name(".part")
        with _file_errors("cannot write the secrets"):
            _remove_tree(part)
            part.mkdir(mode=0o700, parents=True)
            self._write_secrets(release, secrets, part)
            _remove_tree(final)
            part.rename(final)
        self._written.add(final.name)

    def _write_secrets(self, release: Release, secrets: Secrets, part: Path) -> None:
        owner, keys = self.config.key_owner, part / "keys"
        lines = [env_line(image_variable(name), image) for name, image in release.images.items()]
        lines.append(env_line(KEYS_VARIABLE, str(self.memory(release) / "keys")))
        lines += [env_line(name, value) for name, value in secrets.env.items()]
        _write_private(part / "env", "".join(lines), mode=0o600)
        keys.mkdir(mode=0o700)
        for kid, pem in secrets.signing_keys.items():
            _write_private(keys / f"{kid}.pem", pem, mode=0o400)
            os.chown(keys / f"{kid}.pem", owner, -1)
        keys.chmod(0o500)
        os.chown(keys, owner, -1)

    def has_data(self) -> bool:
        volumes = self._run(["docker", "volume", "ls", "--quiet"]).split()
        return f"{self.project}_postgres_data" in volumes

    def has_users(self) -> bool:
        # LEARN: `docker start` bật lại đúng container cũ: cùng image, cùng volume, như Docker vẫn
        # làm khi máy khởi động lại. Không `compose up`: bản mới có thể mang một Postgres khác vào
        # volume đó.
        container = f"{self.project}-{POSTGRES}-1"
        self._run(["docker", "start", container])
        self._wait_for_postgres(container)
        # No table: no migration of `core` ever ran.
        if not self.has_table(ACCOUNTS_TABLE):
            return False
        question = f"SELECT EXISTS (SELECT FROM {ACCOUNTS_TABLE})"
        return self.confirms(question, role=owner_of(ACCOUNTS_TABLE))

    def _wait_for_postgres(self, container: str) -> None:
        # -h, because during the first init Postgres listens on the socket only.
        ready = ["docker", "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]
        deadline = time.monotonic() + POSTGRES_START_SECONDS
        while True:
            try:
                self._run(ready)
            except DeployError as err:
                if time.monotonic() > deadline:
                    message = f"Postgres does not answer, so nobody knows what it holds: {err}"
                    raise DeployError(message) from err
                time.sleep(HEALTH_POLL_SECONDS)
            else:
                return

    def _query(
        self,
        sql: str,
        *,
        role: str,
        database: str = hub_backup.DATABASES[0],
        timeout: int = COMMAND_SECONDS,
    ) -> str:
        # WATCH: nối thẳng bằng `role`, không phải superuser rồi SET ROLE: hàm gài sẵn gọi
        # RESET ROLE là lấy lại quyền cũ. Socket trong container không hỏi mật khẩu.
        psql = ["psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", role, "-d", database, "-c", sql]
        container = f"{self.project}-{POSTGRES}-1"
        return self._run(["docker", "exec", container, *psql], timeout=timeout).strip()

    def has_table(self, table: str, *, timeout: int = COMMAND_SECONDS) -> bool:
        question = f"SELECT to_regclass('{table}') IS NOT NULL"
        return self.confirms(question, role=SUPERUSER, timeout=timeout)

    def confirms(self, question: str, *, role: str, timeout: int = COMMAND_SECONDS) -> bool:
        """Ask the Postgres that runs a question whose answer is yes or no.

        Args:
            question: One SELECT.
            role: Who asks: `owner_of` the table that is read.
            timeout: Seconds.

        Raises:
            DeployError: there is no such answer, which must never pass for a "yes".
        """
        answer = self._query(question, role=role, timeout=timeout)
        if answer not in {"t", "f"}:
            message = "Postgres gave an answer that is neither yes nor no"
            raise DeployError(message)
        return answer == "t"

    def backup(self) -> None:
        script = Path(__file__).with_name("hub_backup.py")
        command = [sys.executable, str(script), "--config", self.config.backup_config]
        self._run([*command, "run", "--kind", "deploy"], timeout=BACKUP_SECONDS, name="backup")

    def migrate(self, release: Release) -> None:
        jobs = self._services(release).jobs["migrate"]
        self._remove_jobs()  # of a deploy that was cut off
        self._database(release)
        for job in jobs:
            self._job(release, job)

    def start(self, release: Release) -> None:
        # WATCH: --no-deps ở mọi chỗ. Để Compose tự đi theo depends_on thì rollback sẽ chạy lại job
        # migration của bản cũ, và Alembic cũ báo lỗi vì không biết revision mới trong database.
        services = self._services(release)
        rules = self._rules(release)
        self._database(release)
        if self.memory(release).name in self._written:
            # An old container of this release may still have a folder mounted that is gone.
            self._compose(release, "rm", "--stop", "--force", CORE)
        self._up(release, *services.first, options=("--remove-orphans",))
        for client in rules.service_clients:
            self._register(release, client)
        for job in services.jobs["setup"]:
            self._job(release, job)
        if services.after_setup:
            self._up(release, *services.after_setup)
        if services.optional:
            self._up(release, *services.optional, wait=False)

    def _database(self, release: Release) -> None:
        """Postgres of this release, with the role passwords of this release."""
        self._up(release, POSTGRES)
        script = ["-w", "/docker-entrypoint-initdb.d", POSTGRES, "bash", "provision-db.sh"]
        self._compose(release, "exec", "-T", *script)

    def _up(
        self, release: Release, *services: str, options: Sequence[str] = (), wait: bool = True
    ) -> None:
        waiting = ("--wait", "--wait-timeout", str(UP_SECONDS)) if wait else ()
        flags = ("--detach", "--no-deps", "--no-build", "--pull", "never", *waiting, *options)
        self._compose(release, "up", *flags, *services, timeout=UP_SECONDS + COMMAND_SECONDS)

    def _job(self, release: Release, job: str) -> None:
        flags = ("--rm", "--no-deps", "-T", "--pull", "never")
        try:
            self._compose(release, "run", *flags, job, timeout=JOB_SECONDS)
        except DeployError:
            # Giving up on the command does not stop the container it started.
            self._remove_jobs()
            raise

    def _remove_jobs(self) -> None:
        for container in self._containers(jobs=True):
            self._run(["docker", "rm", "--force", container])

    def _register(self, release: Release, client: ServiceClient) -> None:
        """Tell `core` the secret of a service client. It stores a hash and replaces the old one."""
        secrets = self._secrets[_folder(release.commit, release.digest)].env
        if client.secret_env not in secrets:
            message = f"no secret {client.secret_env} for the client {client.client_id}"
            raise DeployError(message)
        # LEARN: `-e NAME` không kèm giá trị: docker lấy giá trị từ env của chính nó, nên bí mật
        # không hiện trong `ps`.
        enter = ["docker", "exec", "-e", client.secret_env, f"{self.project}-{CORE}-1"]
        create = ["python", "-m", "core.adapters.cli", "create-client"]
        create += ["--client-id", client.client_id, "--secret-env", client.secret_env]
        create += [part for scope in client.scopes for part in ("--scope", scope)]
        self._run([*enter, *create], extra={client.secret_env: secrets[client.secret_env]})

    def healthy(self, release: Release) -> bool:
        deadline = time.monotonic() + self.config.health_timeout
        try:
            rules = self._rules(release)
            while problem := self._problem(rules):
                if time.monotonic() > deadline:
                    _log(f"{_short(release.commit)} is not healthy: {problem}")
                    return False
                time.sleep(HEALTH_POLL_SECONDS)
            unsteady = [line for line in self._runs(optional=True) if " running 0 " not in line]
        except DeployError as err:
            _log(str(err))
            return False
        if unsteady:
            self.notify(f"⚠️ {_short(release.commit)} runs, but not all of it: {unsteady[0]}")
        return True

    def _problem(self, rules: Rules) -> str | None:
        for path, expected in rules.health:
            if (found := _status_of(self.config.origin + path)) != expected:
                return f"{path} answered {found}, not {expected}"
        # A worker has no page to ask: it is fine when it runs and has stopped restarting.
        before = self._runs()
        time.sleep(self.config.settle_seconds)
        after = self._runs()
        down = [line for line in after if not re.fullmatch(r"\S+ running \d+ (healthy|-)", line)]
        if down or not after:
            return f"not running: {', '.join(down) or 'anything'}"
        return "a container keeps restarting" if before != after else None

    def _runs(self, *, optional: bool = False) -> list[str]:
        """`<name> <status> <restarts> <health>` of the optional containers, or of the rest."""
        health = "{{if .State.Health}}{{.State.Health.Status}}{{else}}-{{end}}"
        mark = f'{{{{if eq (index .Config.Labels "{OPTIONAL_LABEL}") "true"}}}} optional{{{{end}}}}'
        line = "{{.Name}} {{.State.Status}} {{.RestartCount}} " + health + mark
        containers = self._containers(jobs=False)
        if not containers:
            return []
        lines = self._run(["docker", "inspect", "--format", line, *containers]).splitlines()
        chosen = [entry for entry in lines if entry.endswith(" optional") is optional]
        return sorted(entry.removesuffix(" optional") for entry in chosen)

    def check_restore(self) -> None:
        container = f"{self.project}-{POSTGRES}-1"
        if not self._run(["docker", "ps", "--all", "--quiet", "--filter", f"name=^/{container}$"]):
            return  # `make restore` works only with this container
        self._run(["docker", "start", container])
        self._wait_for_postgres(container)
        mark = hub_backup.RESTORE_MARK
        # Not in `hub`: that may be the very database the restore had just dropped.
        ask = f"SELECT EXISTS (SELECT FROM pg_database WHERE datname = '{mark}')"
        if self._query(ask, role=SUPERUSER, database="postgres") != "f":
            message = "the last `make restore` did not finish: run it again before `reinstall`"
            raise DeployError(message)

    def check_schema(self, release: Release) -> None:
        # LEARN: hỏi image biết những revision nào (`alembic history` không cần database), rồi hỏi
        # Postgres đang ở revision nào. Image không biết revision đó thì database mới hơn: chạy
        # được, vì migration chỉ thêm (expand → contract).
        services = json.loads(self._compose(release, "config", "--format", "json"))["services"]
        self._database(release)
        for name in self._services(release).jobs["migrate"]:
            command = services[name].get("command") or []
            if command[:1] != ["alembic"]:
                continue  # Temporal brings its own tool
            schema = services[name]["environment"]["HUB_DB_USER"].removesuffix("_svc")
            ask = [*command[: command.index("upgrade")], "history"]
            isolated = ["docker", "run", "--rm", "--network", "none", "--pull", "never"]
            known = self._run([*isolated, services[name]["image"], *ask])
            head = {revision: bool(mark) for revision, mark in REVISION.findall(known)}
            if not any(head.values()):
                message = f"{name}: cannot read the revisions of the image"
                raise DeployError(message)
            if not head.get(version := self._revision(schema), bool(version)):
                message = (
                    f"schema {schema} is older than the release: reinstall with its migrations"
                )
                raise DeployError(message)

    def _revision(self, schema: str) -> str:
        """The Alembic revision of a schema, empty when no migration ever ran."""
        table = f"{schema}.alembic_version"
        if not self.has_table(table):
            return ""
        return self._query(f"SELECT version_num FROM {table}", role=owner_of(table))

    # --- maintenance. The flag lives with the backups, because `hub_backup` must see it too.

    @property
    def _backup_work(self) -> Path:
        return Path(self.backup_settings.work_dir)

    def in_maintenance(self) -> bool:
        with _backup_errors():
            return hub_backup.in_maintenance(self._backup_work)

    def begin_maintenance(self) -> None:
        with _backup_errors():
            hub_backup.begin_maintenance(self._backup_work)

    def end_maintenance(self) -> None:
        with _backup_errors():
            hub_backup.end_maintenance(self._backup_work)

    def finish_backup(self) -> None:
        with _backup_errors(), hub_backup.exclusive(self._backup_work):
            pass

    def stop_services(self) -> None:
        # WATCH: `docker stop` là đủ để container `unless-stopped` nằm yên cả khi máy khởi động
        # lại; `restart: always` thì không, nên staging không được dùng nó.
        if services := self._services_but_postgres("--all"):
            self._run(["docker", "stop", *services])
        if self._services_but_postgres():
            message = "a service still runs, try again"
            raise DeployError(message)

    def _services_but_postgres(self, *options: str) -> list[str]:
        line = '{{.ID}} {{.Label "com.docker.compose.service"}}'
        label = f"label=com.docker.compose.project={self.project}"
        listed = self._run(["docker", "ps", *options, "--filter", label, "--format", line])
        found = [entry.partition(" ") for entry in listed.splitlines()]
        return [container for container, _, service in found if service != POSTGRES]

    def notify(self, text: str) -> None:
        settings = self.backup_settings
        try:
            hub_backup.send_telegram(
                f"{text}\n{self.project}: journalctl -u hub-deploy",
                token_file=Path(settings.bot_token_file),
                chat_id_file=Path(settings.chat_id_file),
            )
        except hub_backup.BackupError as err:
            _log(f"could not send a message: {err}")

    def clean(self, keep: Sequence[tuple[str, str]]) -> None:
        kept = {_folder(commit, digest) for commit, digest in keep}
        releases = Path(self.config.state_dir) / "releases"
        try:
            used = self._images_in(releases / name for name in kept)
            for folder in [path for path in releases.iterdir() if path.name not in kept]:
                unused = self._images_in([folder]) - used
                _remove_tree(folder)
                for image in sorted(unused):
                    # Not every image of a release runs here, so some were never pulled.
                    with contextlib.suppress(DeployError):
                        self._run(["docker", "image", "rm", image])
            for folder in Path(self.config.run_dir).iterdir():
                if folder.name not in kept:
                    _remove_tree(folder)
        except (DeployError, OSError) as err:
            _log(f"old files stay for now: {err}")

    def _images_in(self, folders: Iterator[Path] | Sequence[Path]) -> set[str]:
        found: set[str] = set()
        for folder in folders:
            with contextlib.suppress(OSError, ValueError, KeyError):
                document = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
                found.update(document["images"].values())
        return found

    # --- for `hub_restart.py` and `hub_watch.py`

    def statuses(self, *, timeout: int) -> dict[str, str]:
        """Service -> `<status> <health>`, like "running healthy" or "exited -". No jobs."""
        found = self._containers(jobs=False, timeout=timeout)
        if not found:
            return {}
        line = '{{index .Config.Labels "com.docker.compose.service"}} {{.State.Status}} '
        line += "{{if .State.Health}}{{.State.Health.Status}}{{else}}-{{end}}"
        shown = self.docker("inspect", "--format", line, *found, timeout=timeout)
        entries = [entry.partition(" ") for entry in shown.splitlines()]
        return {service: status for service, _, status in entries}

    def docker(self, *args: str, timeout: int) -> str:
        return self._run(["docker", *args], timeout=timeout)

    # --- running commands

    def _rules(self, release: Release) -> Rules:
        with _file_errors(f"cannot read {RULES_FILE}"):
            return Rules.parse(
                (self.files(release) / "deploy" / RULES_FILE).read_text(encoding="utf-8")
            )

    def _services(self, release: Release) -> Services:
        return Services.parse(self._compose(release, "config", "--format", "json"))

    def _containers(self, *, jobs: bool, timeout: int = COMMAND_SECONDS) -> list[str]:
        labels = (f"project={self.project}", f"oneoff={jobs}")
        filters = [
            part for label in labels for part in ("--filter", f"label=com.docker.compose.{label}")
        ]
        return self._run(["docker", "ps", "--all", "--quiet", *filters], timeout=timeout).split()

    def _compose(
        self,
        release: Release,
        *args: str,
        placeholders: Mapping[str, str] | None = None,
        timeout: int = COMMAND_SECONDS,
    ) -> str:
        """Run Compose with the secrets of `release`, or with `placeholders` instead of them."""
        deploy = self.files(release) / "deploy"
        command = ["docker", "compose", "--project-name", self.project]
        command += ["--env-file", str(deploy / PUBLIC_ENV)]
        if placeholders is None:
            command += ["--env-file", str(self.memory(release) / "env")]
        for name in COMPOSE_FILES:
            command += ["--file", str(deploy / name)]
        return self._run([*command, *args], timeout=timeout, extra=placeholders)

    def _run(
        self,
        args: Sequence[str],
        *,
        timeout: int = COMMAND_SECONDS,
        extra: Mapping[str, str] | None = None,
        name: str = "",
    ) -> str:
        """Run a command to its end and return its output. Secrets never go into `args`."""
        name = name or args[0]
        env = {key: os.environ[key] for key in PASSED_ON if key in os.environ}
        try:
            result = subprocess.run(
                args,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=True,
                timeout=timeout,
                env={**env, **(extra or {})},
            )
        except OSError as err:
            message = f"cannot run {name}: {err.strerror}"
            raise DeployError(message) from err
        except subprocess.TimeoutExpired as err:
            message = f"{name} took longer than {timeout} s"
            raise DeployError(message) from err
        except subprocess.CalledProcessError as err:
            output = (err.stderr or err.stdout).decode(errors="replace").strip()
            message = f"{name} failed: {self._redact(output)}"
            raise DeployError(message) from None  # the original holds the output unredacted
        return result.stdout.decode(errors="replace")

    def _redact(self, text: str) -> str:
        for secrets in self._secrets.values():
            for value in secrets.values:
                if len(value) >= REDACT_FROM:
                    text = text.replace(value, "***")
        return "\n".join(text.splitlines()[-ERROR_LINES:])


def _digest_part(digest: str) -> str:
    return digest.removeprefix("sha256:")[:12]


def _folder(commit: str, digest: str) -> str:
    # CI may build a commit twice; the containers of the first build still mount its files.
    return f"{commit}-{_digest_part(digest)}"


@contextlib.contextmanager
def _file_errors(what: str) -> Iterator[None]:
    try:
        yield
    except OSError as err:
        message = f"{what}: {err.strerror}"
        raise DeployError(message) from err


@contextlib.contextmanager
def _backup_errors() -> Iterator[None]:
    try:
        yield
    except hub_backup.BackupError as err:
        raise DeployError(str(err)) from err


def _write_private(path: Path, text: str, *, mode: int) -> None:
    with open(path, "x", encoding="utf-8", opener=_private) as out:
        out.write(text)
    path.chmod(mode)


def _remove_tree(path: Path) -> None:
    if path.exists():
        for folder in [path, *(item for item in path.rglob("*") if item.is_dir())]:
            if not folder.is_symlink():
                folder.chmod(0o700)
        shutil.rmtree(path)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect to some page that works must not count as an answer."""

    def redirect_request(self, *_args: object, **_kwargs: object) -> None:
        return None


def _status_of(url: str) -> int | str:
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(url, timeout=HEALTH_REQUEST_SECONDS) as answer:
            return int(answer.status)
    except urllib.error.HTTPError as err:
        return err.code
    except (OSError, ValueError, http.client.HTTPException) as err:
        return f"nothing ({err!r})"


# --- command line ----------------------------------------------------------------------------

LOCK_WAIT_SECONDS: Final = 10
TERMINATED: Final = 128 + signal.SIGTERM
MAINTENANCE_ON: Final = "maintenance: on"  # `make restore` looks for this very line


def _commit(text: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{7,40}", text):
        message = "not a commit"
        raise argparse.ArgumentTypeError(message)
    return text


def _parse(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="hub-deploy", description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--config", type=Path, help=f"default: {DEFAULT_CONFIG}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="install the newest release, if there is one (the timer)")
    back = commands.add_parser("rollback", help="go to a release that ran before, then pause")
    back.add_argument("--to", type=_commit, help="commit; default: the one before")
    commands.add_parser("pause", help="stop installing new releases")
    again = commands.add_parser("resume", help="install new releases again")
    again.add_argument("--retry", action="store_true", help="forget which releases failed")
    commands.add_parser("maintenance", help="before a restore: stop everything but Postgres")
    end = commands.add_parser("reinstall", help="after a restore: migrate, start, end maintenance")
    end.add_argument(
        "--no-migrate",
        action="store_true",
        help="the database is newer than the current release (it was rolled back)",
    )
    commands.add_parser("status", help="what runs, what failed, what is wrong")
    return parser.parse_args(argv)


def _describe(state: State) -> str:
    lines = [
        f"current:  {state.current or 'nothing installed yet'}",
        f"previous: {state.previous or '-'}",
        f"updates:  {'paused' if state.paused else 'on'}",
        *(f"failed:   {commit}" for commit in sorted(state.failed)),
    ]
    if state.attempt is not None:
        lines.append(f"unfinished: {state.attempt.kind} of {state.attempt.commit}")
    if state.trouble is not None:
        since = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(state.trouble.since))
        lines.append(f"no update is possible since {since}: {state.trouble.key}")
    return "\n".join(lines)


def _maintenance(config: Config) -> str:
    """Never "off" when that is not certain."""
    try:
        on = DockerHost.from_config(config).in_maintenance()
    except DeployError as err:
        return f"maintenance: unknown, {_first_line(err)}"
    return MAINTENANCE_ON if on else "maintenance: off"


def _change(options: argparse.Namespace, config: Config, store: StateStore) -> Outcome | None:
    """The commands that need the lock. Returns nothing when there is nothing to report."""
    if options.command == "pause":
        pause(store)
        return None
    if options.command == "resume":
        resume(store, retry=options.retry)
        return None
    host = DockerHost.from_config(config)
    if options.command == "maintenance":
        maintain(host)
        return None
    if options.command == "reinstall":
        return reinstall(host, store, migrate=not options.no_migrate)
    if options.command == "rollback":
        return rollback(host, store, to=options.to or "")
    return update(host, store, now=time.time())


def _execute(options: argparse.Namespace) -> int:
    config = load_config(options.config)
    directory = Path(config.state_dir)
    store = StateStore(directory / STATE)
    if options.command != "status":
        with exclusive(directory, wait=LOCK_WAIT_SECONDS):
            outcome = _change(options, config, store)
        if outcome is not None:
            _log(outcome.value)
        if outcome not in {None, *GOOD}:
            return 1
        if options.command == "run":
            return 0
    # First, so that it is seen although the state may be damaged.
    _say(_maintenance(config) + "\n")
    _say(_describe(store.load()) + "\n")
    return 0


def _say(text: str) -> None:
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except OSError:
        _go_quiet()


def _go_quiet() -> None:
    """Nobody reads any more. Python would fail at exit over the text it could not write."""
    nowhere = os.open(os.devnull, os.O_WRONLY)
    os.dup2(nowhere, 1)
    os.dup2(nowhere, 2)
    os.close(nowhere)


def main(argv: Sequence[str]) -> int:
    """Exit 0 when it worked, 1 when it did not, 2 for a wrong command line."""
    options = _parse(argv)
    os.umask(0o077)
    # `systemctl stop` must unwind the `with` blocks; the next run finishes what was begun.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(TERMINATED))
    try:
        return _execute(options)
    except DeployError as err:
        _log(str(err))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
