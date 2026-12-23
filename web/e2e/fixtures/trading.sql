-- Fixed journal rows for web/e2e/trading.spec.ts (`make e2e-seed-trading`, role trading_svc).
-- WATCH: chỉ ghi nhật ký. Không đụng halt_state (seed không được tắt kill switch) và
-- account_snapshot (snapshot giả "không vị thế" sẽ mở đường cho release).
-- Trạng thái đều là trạng thái đã kết thúc: không giữ chỗ của cặp tiền nào.
BEGIN;

DELETE FROM trading.trade_events WHERE trade_id IN (
    'e2e00000-0000-4000-8000-000000000001', 'e2e00000-0000-4000-8000-000000000002');
DELETE FROM trading.trades WHERE id IN (
    'e2e00000-0000-4000-8000-000000000001', 'e2e00000-0000-4000-8000-000000000002');

INSERT INTO trading.trades (
    id, symbol, side, strategy, status, candle_open_at, entry_price, stop_loss, take_profit, qty,
    leverage, client_order_id, reject_reason, realized_pnl, fees, opened_at, closed_at,
    created_at, updated_at)
VALUES
    ('e2e00000-0000-4000-8000-000000000001', 'BTCUSDT', 'buy', 'e2e_seed', 'closed',
     '2026-01-01T00:00:00Z', 100000, 99000, 102000, 0.05, 3, 'e2e00000000040008000000000000001',
     NULL, 12.5, 0.55, now(), now(), now(), now()),
    ('e2e00000-0000-4000-8000-000000000002', 'ETHUSDT', 'sell', 'e2e_seed', 'rejected_by_risk',
     '2026-01-01T00:00:00Z', NULL, NULL, NULL, NULL, NULL, NULL,
     'max_trades_per_day', NULL, NULL, NULL, NULL, now() - interval '1 second', now());

INSERT INTO trading.trade_events (trade_id, at, kind, detail) VALUES
    ('e2e00000-0000-4000-8000-000000000001', now(), 'signal', '{"strategy": "e2e_seed"}'),
    ('e2e00000-0000-4000-8000-000000000001', now(), 'approval', '{"outcome": "approved"}'),
    ('e2e00000-0000-4000-8000-000000000001', now(), 'stop_loss_verified', '{}'),
    ('e2e00000-0000-4000-8000-000000000001', now(), 'closed', '{"realized_pnl": "12.5"}'),
    ('e2e00000-0000-4000-8000-000000000002', now(), 'risk', '{"reason": "max_trades_per_day"}');

COMMIT;
