"""Activities of scan, sync and the kill switch: thin, each calls one use case.

Like `activities.py`, every payload is made of strings and numbers; no key ever crosses Temporal.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from prometheus_client import Gauge
from temporalio import activity

from trading.adapters.temporal.activities import NO_POSITION_REASON, PlaceResult, SignalDTO
from trading.application.kill_switch import KillSwitchUseCases
from trading.application.scan import ScanMarket
from trading.application.sync import SyncAccount, SyncReport
from trading.domain.trade import kill_close_client_order_id

# WATCH: 0 cho tới lần sync thành công đầu tiên của process; rule `SyncStale` phải tính tới điều đó.
LAST_SYNC: Final = Gauge(
    "hub_trading_last_sync_timestamp_seconds", "Unix time of the last successful account sync."
)


@dataclass(frozen=True, slots=True, kw_only=True)
class NoteDTO:
    title: str
    severity: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncReportDTO:
    closed: int
    notes: list[NoteDTO]

    @classmethod
    def from_report(cls, report: SyncReport) -> SyncReportDTO:
        notes = [NoteDTO(title=n.title, severity=n.severity) for n in report.notes]
        return cls(closed=report.closed, notes=notes)


@dataclass(frozen=True, slots=True, kw_only=True)
class KillScanDTO:
    symbols: list[str]
    clean: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class KillCloseRequest:
    """`run` is part of the close's `clOrdId`, so a second run never reuses an id."""

    halt_id: str
    symbol: str
    run: str
    attempt: int


class ScanActivities:
    def __init__(self, scan: ScanMarket) -> None:
        self._scan = scan

    def all(self) -> list[Callable[..., Any]]:
        return [self.scan_market]

    @activity.defn(name="scan_market")
    async def scan_market(self) -> list[SignalDTO]:
        return [SignalDTO.from_domain(s) for s in await self._scan()]


class SyncActivities:
    def __init__(self, sync: SyncAccount) -> None:
        self._sync = sync

    def all(self) -> list[Callable[..., Any]]:
        return [self.sync_account]

    @activity.defn(name="sync_account")
    async def sync_account(self) -> SyncReportDTO:
        report = await self._sync()
        LAST_SYNC.set_to_current_time()
        return SyncReportDTO.from_report(report)


class KillSwitchActivities:
    def __init__(self, use_cases: KillSwitchUseCases) -> None:
        self._uc = use_cases

    def all(self) -> list[Callable[..., Any]]:
        return [self.cancel_all, self.scan, self.close, self.reconcile_close, self.settle]

    @activity.defn(name="kill_cancel_all")
    async def cancel_all(self) -> int:
        return await self._uc.cancel()

    @activity.defn(name="kill_scan")
    async def scan(self) -> KillScanDTO:
        state = await self._uc.scan()
        return KillScanDTO(symbols=list(state.symbols), clean=state.clean)

    @activity.defn(name="kill_close")
    async def close(self, request: KillCloseRequest) -> PlaceResult:
        closed = await self._uc.close(
            uuid.UUID(request.halt_id), request.symbol, request.run, request.attempt
        )
        if closed is None:
            return PlaceResult(status="rejected", exchange_order_id=None, reason=NO_POSITION_REASON)
        return PlaceResult.from_order(closed)

    @activity.defn(name="kill_reconcile_close")
    async def reconcile_close(self, request: KillCloseRequest) -> PlaceResult:
        client_order_id = kill_close_client_order_id(
            uuid.UUID(request.halt_id), request.symbol, run=request.run, attempt=request.attempt
        )
        return PlaceResult.from_order(await self._uc.reconcile(request.symbol, client_order_id))

    @activity.defn(name="kill_settle")
    async def settle(self) -> int:
        return await self._uc.settle()
