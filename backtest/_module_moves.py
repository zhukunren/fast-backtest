"""Historical imports for backtest modules grouped by domain."""

MOVED_MODULES = {
    "engine_batch": "backtest.runners.batch",
    "engine_batch_cache": "backtest.runners.batch_cache",
    "engine_batch_parallel_common": "backtest.runners.batch_parallel_common",
    "engine_batch_parallel_support": "backtest.runners.batch_parallel_support",
    "engine_batch_support": "backtest.runners.batch_support",
    "engine_one_stock": "backtest.runners.one_stock",
    "engine_one_stock_data": "backtest.runners.one_stock_data",
    "engine_one_stock_signals": "backtest.runners.one_stock_signals",
    "fixed_rebalance_runner": "backtest.runners.fixed_rebalance",
    "risk_control": "backtest.risk.control",
    "risk_execution": "backtest.risk.execution",
    "risk_fill_metadata": "backtest.risk.fill_metadata",
    "risk_ledger": "backtest.risk.ledger",
    "risk_limits": "backtest.risk.limits",
    "risk_lot_rules": "backtest.risk.lot_rules",
    "single_runner": "backtest.runners.single",
    "slot_broker_risk_fills": "backtest.broker.slot_risk_fills",
    "slot_broker_risk_primitives": "backtest.broker.slot_risk_primitives",
    "static_allocation": "backtest.allocation.static",
    "static_allocation_contracts": "backtest.allocation.static_contracts",
}
