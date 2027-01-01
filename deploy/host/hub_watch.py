#!/usr/bin/env python3
"""Tell the phone of the owner when something of the Hub is dead (ADR-023).

Runs as root on the server with its own Python (3.12 or later) and nothing but the standard library.
A timer starts it every two minutes. `ops` finds dead workers and asks to restart them, but it
cannot see that Temporal, Postgres, Docker or `ops` itself is dead. This script goes through none of
what it watches: it asks Docker, and sends through the alert bot.

It repairs nothing. The first half of this file decides, `Server` in the second half does the work.
"""

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Protocol

import hub_backup
import hub_deploy
import hub_restart
from hub_deploy import DeployError, DockerHost, LockedError, StateStore

CHECKS_BEFORE_TELLING: Final = 3
HEARTBEAT_SECONDS: Final = 600
DOCKER: Final = "docker"
POSTGRES: Final = "postgres"
OPS_WORKER: Final = "ops-worker"
# Every release has these. The others are missed only while their container exists: an older release
# has no `ops`, and a container that was removed is in no list.
ALWAYS: Final = ("core", "gateway", POSTGRES, "temporal")
FINE: Final = re.compile(r"running (healthy|-)")
NO_ANSWER: Final = "does not answer"


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchState:
    """What the last check left behind."""

    misses: Mapping[str, int] = field(default_factory=dict)  # component -> bad checks in a row
    told: frozenset[str] = frozenset()  # the owner knows, and waits to hear that it is over


class WatchHost(Protocol):
    """The server. A step that cannot tell raises `DeployError`."""

    def pause_reason(self) -> str:
        """Why nothing may be counted now. Empty when there is no reason."""

    def statuses(self) -> dict[str, str]:
        """Service -> `<status> <health>`, as in `DockerHost.statuses`."""

    def ops_is_silent(self) -> bool:
        """Whether `ops-worker` has written no check for `HEARTBEAT_SECONDS`."""

    def send(self, text: str) -> bool:
        """Whether the message arrived. Never raises."""

    def log(self, text: str) -> None:
        """One line in the journal. Never raises."""


# --- decisions -------------------------------------------------------------------------------


def watch(host: WatchHost, store: "WatchStore") -> bool:
    """One check. False when there was a message and it could not be sent."""
    if reason := host.pause_reason():
        host.log(f"no check: {reason}")
        return True
    before = store.load()
    found = problems(host)
    for component, problem in sorted(found.items()):
        host.log(f"{component}: {problem}")
    after, messages = decide(before, found)
    sent = not messages or host.send("\n".join(messages))
    # WATCH: gửi TRƯỚC rồi mới ghi "đã báo". Ngược lại thì mất mạng một lần là sự cố đó không bao
    # giờ được báo. Mất điện ở giữa thì nhận tin hai lần, chấp nhận được.
    store.save(after if sent else _not_told(before, after))
    return sent


def problems(host: WatchHost) -> dict[str, str]:
    """Component -> what is wrong. Fixed words only: output of a command stays in the journal."""
    try:
        statuses = host.statuses()
    except DeployError as err:
        host.log(f"docker: {err}")
        return {DOCKER: NO_ANSWER}
    found = {name: "there is no container" for name in ALWAYS if name not in statuses}
    for service, status in statuses.items():
        if not FINE.fullmatch(status):
            word, _, health = status.partition(" ")
            found[service] = f"the container is {health if word == 'running' else word}"
    # Each of the two may have a problem of its own already, and then the question says nothing new.
    if OPS_WORKER in statuses and not found.keys() & {OPS_WORKER, POSTGRES}:
        try:
            if host.ops_is_silent():
                found[OPS_WORKER] = f"no check for more than {HEARTBEAT_SECONDS // 60} minutes"
        except DeployError as err:
            host.log(f"postgres: {err}")
            found[POSTGRES] = NO_ANSWER
    return found


def decide(before: WatchState, found: Mapping[str, str]) -> tuple[WatchState, list[str]]:
    """What to remember, and what to send now."""
    misses = {name: before.misses.get(name, 0) + 1 for name in found}
    unknown = {name: count for name, count in before.misses.items() if _unknown(name, found)}
    told = {name for name in before.told if name in found or name in unknown}
    over = sorted(before.told - told)
    bad = {name for name, count in misses.items() if count >= CHECKS_BEFORE_TELLING}
    new = sorted(bad - told)
    after = WatchState(misses=unknown | misses, told=frozenset({*told, *new}))
    messages = [f"🔥 {name}: {found[name]}{_advice(name)}" for name in new]
    return after, [*messages, *(f"✅ {name} is fine again" for name in over)]


def _unknown(component: str, found: Mapping[str, str]) -> bool:
    # WATCH: "không thấy lỗi" khác "đã khoẻ". Docker không trả lời thì không ai biết container ra
    # sao, Postgres chết thì không đọc được nhịp của ops-worker; báo "đã hết" lúc đó là báo sai.
    if component in found:
        return False
    return DOCKER in found or (component == OPS_WORKER and POSTGRES in found)


def _advice(component: str) -> str:
    # `ops` asks to restart these two; the button is on that page of the Hub.
    return ". Mở Hub, mục Duyệt." if component in hub_restart.SERVICES else ""


def _not_told(before: WatchState, after: WatchState) -> WatchState:
    """`after`, but the owner still knows only what they knew before."""
    ended = {name: before.misses[name] for name in before.told if name not in after.misses}
    return WatchState(misses=ended | {**after.misses}, told=before.told)


# --- what is remembered ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WatchStore:
    path: Path

    def load(self) -> WatchState:
        """The state of the last check, or an empty one: a lost count is worth no more than that."""
        try:
            return _parse_state(json.loads(self.path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return WatchState()
        except (OSError, ValueError, TypeError, KeyError) as err:
            _log(f"counting starts again, {self.path} cannot be used: {err}")
            return WatchState()

    def save(self, state: WatchState) -> None:
        document = {"misses": dict(state.misses), "told": sorted(state.told)}
        hub_deploy.save_json(self.path, document)


def _parse_state(document: Any) -> WatchState:
    misses, told = document["misses"], document["told"]
    if not isinstance(misses, dict) or not all(type(count) is int for count in misses.values()):
        message = "misses are not numbers"
        raise TypeError(message)
    if not isinstance(told, list) or not {*told} <= misses.keys():
        message = "told does not fit the misses"
        raise ValueError(message)
    return WatchState(misses=misses, told=frozenset(told))


# --- the server ------------------------------------------------------------------------------

STATE: Final = "watch.json"
COMMAND_SECONDS: Final = 20
HEARTBEAT_TABLE: Final = "ops.component_status"


@dataclass(frozen=True, slots=True, kw_only=True)
class Server:
    docker: DockerHost

    @classmethod
    def from_config(cls, config: hub_deploy.Config) -> "Server":
        return cls(docker=DockerHost.from_config(config))

    def pause_reason(self) -> str:
        directory = Path(self.docker.config.state_dir)
        try:
            # WATCH: chỉ thử khoá rồi nhả ngay. Giữ nó suốt lượt kiểm thì chính việc canh lại cản
            # deploy và restart. Deploy bắt đầu giữa chừng chỉ gây một lần hỏng, chưa đủ để nhắn.
            with hub_deploy.exclusive(directory, wait=0):
                pass
        except LockedError:
            return "a deploy or a restart is running"
        if self.docker.in_maintenance():
            return "maintenance"
        if StateStore(directory / hub_deploy.STATE).load().current is None:
            return "nothing is installed"
        return ""

    def statuses(self) -> dict[str, str]:
        return self.docker.statuses(timeout=COMMAND_SECONDS)

    def ops_is_silent(self) -> bool:
        # No table: the release that runs is older than `ops`, or its migration did not run yet.
        exists = f"SELECT to_regclass('{HEARTBEAT_TABLE}') IS NOT NULL"
        if not self.docker.confirms(exists, timeout=COMMAND_SECONDS):
            return False
        # An empty table counts as silence: the Schedule in Temporal is missing.
        return self.docker.confirms(
            f"SELECT coalesce(max(checked_at) < now() - interval '{HEARTBEAT_SECONDS} seconds',"
            f" true) FROM {HEARTBEAT_TABLE}",
            timeout=COMMAND_SECONDS,
        )

    def send(self, text: str) -> bool:
        settings = self.docker.backup_settings
        try:
            hub_backup.send_telegram(
                f"{text}\n{self.docker.project}: journalctl -u hub-watch",
                token_file=Path(settings.bot_token_file),
                chat_id_file=Path(settings.chat_id_file),
            )
        except hub_backup.BackupError as err:
            self.log(f"could not send a message: {err}")
            return False
        return True

    def log(self, text: str) -> None:
        _log(text)


def _log(text: str) -> None:
    sys.stderr.write(f"hub-watch: {text}\n")
    sys.stderr.flush()


# --- command line ----------------------------------------------------------------------------


def main(argv: Sequence[str]) -> int:
    """Exit 1 when there was no check, or when its message could not be sent."""
    summary = (__doc__ or "").split("\n", maxsplit=1)[0]
    parser = argparse.ArgumentParser(prog="hub-watch", description=summary)
    parser.add_argument("--config", type=Path, required=True)
    options = parser.parse_args(argv)
    try:
        config = hub_deploy.load_config(options.config)
        store = WatchStore(Path(config.state_dir) / STATE)
        return 0 if watch(Server.from_config(config), store) else 1
    except DeployError as err:
        _log(str(err))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
