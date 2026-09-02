"""Session binding for an explicitly selected PIT universe snapshot."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from core.universe import (
    UniverseResolution,
    build_config_universe_spec,
    build_fixed_rebalance_universe_resolution,
)


def _attach_universe_to_meta(ctx: Any) -> None:
    resolution = getattr(ctx, "universe_resolution", None)
    meta = getattr(ctx, "meta", None)
    if resolution is None or not isinstance(meta, dict):
        return
    to_dict = getattr(resolution, "to_dict", None)
    if not callable(to_dict):
        return
    universe = to_dict()
    meta["universe"] = universe
    if getattr(ctx, "pit_snapshot", None) is None or not isinstance(universe, dict):
        return
    data_identity = meta.get("data_identity")
    if not isinstance(data_identity, dict):
        data_identity = {}
    data_identity["universe_resolution"] = {
        key: universe.get(key)
        for key in ("source", "stock_count", "stock_code_hash", "metadata")
        if key in universe
    }
    meta["data_identity"] = data_identity


def _can_resolve_config_universe(cfg: Any) -> bool:
    backtest = getattr(cfg, "backtest", None)
    return all(hasattr(backtest, attr) for attr in ("universe_prefixes", "exclude_bj", "exclude_st"))


def bind_runtime_universe(
    ctx: Any,
    *,
    stock_code_list: Sequence[str] | None,
    fixed_rebalance: bool,
) -> tuple[str, ...] | None:
    if fixed_rebalance:
        ctx.universe_resolution = build_fixed_rebalance_universe_resolution(cfg=ctx.cfg)
        _attach_universe_to_meta(ctx)
        return None

    pit_snapshot = getattr(ctx, "pit_snapshot", None)
    if pit_snapshot is not None:
        backtest = ctx.cfg.backtest
        provider = pit_snapshot.universe_provider()
        pit_codes = provider.candidate_codes(
            stock_codes=stock_code_list,
            prefixes=getattr(backtest, "universe_prefixes", ()) or (),
            exclude_bj=bool(getattr(backtest, "exclude_bj", False)),
            exclude_st=bool(getattr(backtest, "exclude_st", False)),
        )
        if not pit_codes:
            raise ValueError("PIT universe resolves to no stock codes")
        ctx.universe_resolution = UniverseResolution(
            spec=build_config_universe_spec(cfg=ctx.cfg, strategy_spec=ctx.strategy_spec),
            stock_code_list=pit_codes,
            source="pit.snapshot",
            metadata={
                "resolved_count": len(pit_codes),
                "membership_policy": "historical_as_of_trade_date",
                "pit_snapshot": dict(pit_snapshot.identity),
            },
        )
        _attach_universe_to_meta(ctx)
        return pit_codes

    if stock_code_list is None and not _can_resolve_config_universe(ctx.cfg):
        return None
    from backtest.engine_batch_support import resolve_backtest_universe

    resolution = resolve_backtest_universe(
        cfg=ctx.cfg,
        stock_code_list=stock_code_list,
        strategy_spec=ctx.strategy_spec,
    )
    ctx.universe_resolution = resolution
    _attach_universe_to_meta(ctx)
    return tuple(resolution.stock_code_list)


__all__ = ["bind_runtime_universe"]
