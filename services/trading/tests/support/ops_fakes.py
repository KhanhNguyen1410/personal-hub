"""Fake scan, sync and kill-switch activities under the real names, for workflow tests.

Like `trade_fakes`: they play the layer below the activity (what it returns, how often it was
called) so the workflow's own decisions are what the test sees.
"""

import asyncio
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from temporalio import activity

from hub_common.temporal.approval import NotificationRequest
from trading.adapters.temporal.activities import PlaceResult, SignalDTO
from trading.adapters.temporal.ops_activities import (
    KillCloseRequest,
    KillScanDTO,
    NoteDTO,
    SyncReportDTO,
)
from trading.domain.errors import ExchangeRejected, ExchangeUnavailable

HANG: Final = 3600.0


class OpsOutageError(RuntimeError):
    """What a fake raises for a lost answer, a missing order or a busy exchange."""


@dataclass
class Notifier:
    """`send_notification` under its real name."""

    sent: list[NotificationRequest] = field(default_factory=list)

    def activities(self) -> list[Callable[..., Any]]:
        @activity.defn(name="send_notification")
        async def send_notification(request: NotificationRequest) -> None:
            self.sent.append(request)

        return [send_notification]

    def severities(self) -> list[str]:
        return [n.severity for n in self.sent]


@dataclass
class FakeScan:
    signals: list[SignalDTO] = field(default_factory=list)
    calls: Counter[str] = field(default_factory=Counter)

    def activities(self) -> list[Callable[..., Any]]:
        @activity.defn(name="scan_market")
        async def scan_market() -> list[SignalDTO]:
            self.calls["scan_market"] += 1
            return self.signals

        return [scan_market]


@dataclass
class FakeSync:
    report: SyncReportDTO = field(default_factory=lambda: SyncReportDTO(closed=0, notes=[]))
    failures: int = 0
    calls: Counter[str] = field(default_factory=Counter)

    def activities(self) -> list[Callable[..., Any]]:
        @activity.defn(name="sync_account")
        async def sync_account() -> SyncReportDTO:
            self.calls["sync_account"] += 1
            if self.calls["sync_account"] <= self.failures:
                raise OpsOutageError
            return self.report

        return [sync_account]


# What `kill_close` does on a given attempt:
#   ok              closes the position, answers
#   no_position     there is nothing to close
#   landed_lost     closes it, then the answer is lost (raises)
#   timeout_landed  closes it, then hangs past start-to-close
#   unseen          raises and nothing happened (reconcile finds nothing)
#   stuck           answers "placed" but the position stays (the exchange did not really close it)
#   refused         the exchange refused the close (ExchangeRejected): provably nothing sent
#   read_failed     the position read before the send failed (ExchangeUnavailable): nothing sent
CloseMode = Literal[
    "ok", "landed_lost", "timeout_landed", "unseen", "stuck", "refused", "read_failed"
]


@dataclass
class FakeKill:
    positions: set[str] = field(default_factory=set)
    # Symbols with a trade whose entry may still land; cleared by `kill_settle`.
    in_flight: set[str] = field(default_factory=set)
    cancelled: int = 3
    cancel_fails: bool = False
    modes: dict[int, CloseMode] = field(default_factory=dict)  # per attempt; default "ok"
    default_mode: CloseMode = "ok"
    settle_resolves: bool = True
    calls: Counter[str] = field(default_factory=Counter)
    order: list[str] = field(default_factory=list)  # every activity, in the order it ran
    closes: list[tuple[str, int]] = field(default_factory=list)  # (symbol, attempt)
    runs: list[str] = field(default_factory=list)  # the `run` of every close request
    landed: set[tuple[str, str, int]] = field(default_factory=set)
    gate: asyncio.Event | None = None  # `kill_cancel_all` waits for it when set
    started: asyncio.Event = field(default_factory=asyncio.Event)
    hang_symbol: str | None = None  # `kill_close` of this symbol hangs (worker-restart test)
    scan_failures: int = 0  # the next N `kill_scan` attempts raise (the exchange is unreachable)
    hanging: asyncio.Event = field(default_factory=asyncio.Event)

    def activities(self) -> list[Callable[..., Any]]:
        return [*self._reads(), *self._closing()]

    def _reads(self) -> list[Callable[..., Any]]:
        @activity.defn(name="kill_cancel_all")
        async def kill_cancel_all() -> int:
            self.calls["kill_cancel_all"] += 1
            self.order.append("kill_cancel_all")
            self.started.set()
            if self.gate is not None:
                await self.gate.wait()
            if self.cancel_fails:
                raise OpsOutageError
            cancelled, self.cancelled = self.cancelled, 0  # a second call finds nothing left
            return cancelled

        @activity.defn(name="kill_scan")
        async def kill_scan() -> KillScanDTO:
            self.calls["kill_scan"] += 1
            self.order.append("kill_scan")
            if self.scan_failures > 0:
                self.scan_failures -= 1
                raise OpsOutageError
            symbols = sorted(self.positions | self.in_flight)
            return KillScanDTO(symbols=symbols, clean=not self.positions and not self.in_flight)

        @activity.defn(name="kill_settle")
        async def kill_settle() -> int:
            self.calls["kill_settle"] += 1
            self.order.append("kill_settle")
            if self.settle_resolves:
                self.in_flight.clear()
            return len(self.in_flight)

        return [kill_cancel_all, kill_scan, kill_settle]

    def _closing(self) -> list[Callable[..., Any]]:
        @activity.defn(name="kill_close")
        async def kill_close(request: KillCloseRequest) -> PlaceResult:
            self.calls["kill_close"] += 1
            self.order.append("kill_close")
            self.closes.append((request.symbol, request.attempt))
            self.runs.append(request.run)
            return await self._close(request)

        @activity.defn(name="kill_reconcile_close")
        async def kill_reconcile_close(request: KillCloseRequest) -> PlaceResult:
            self.calls["kill_reconcile_close"] += 1
            self.order.append("kill_reconcile_close")
            if (request.run, request.symbol, request.attempt) not in self.landed:
                raise OpsOutageError
            return PlaceResult(status="placed", exchange_order_id="close-1", reason=None)

        return [kill_close, kill_reconcile_close]

    async def _close(self, request: KillCloseRequest) -> PlaceResult:
        symbol, attempt = request.symbol, request.attempt
        if symbol == self.hang_symbol:
            self.hanging.set()
            await asyncio.sleep(HANG)  # cancelled when its worker stops
        mode = self.modes.get(attempt, self.default_mode)
        if mode == "unseen":
            raise OpsOutageError
        if mode == "refused":
            message = "bybit 110007: not enough margin"
            raise ExchangeRejected(message, code="110007")
        if mode == "read_failed":
            message = "GET /v5/position/list: ReadTimeout"
            raise ExchangeUnavailable(message)
        if symbol not in self.positions and mode != "stuck":
            return PlaceResult(status="rejected", exchange_order_id=None, reason="no_position")
        if mode != "stuck":
            self.positions.discard(symbol)
            self.landed.add((request.run, symbol, attempt))
        if mode == "landed_lost":
            raise OpsOutageError
        if mode == "timeout_landed":
            await asyncio.sleep(HANG)
        return PlaceResult(status="placed", exchange_order_id="close-1", reason=None)


def note(title: str, severity: str = "info") -> NoteDTO:
    return NoteDTO(title=title, severity=severity)
