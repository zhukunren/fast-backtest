"""Session binding for an explicitly selected PIT universe snapshot."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from core.universe import UniverseResolution, build_config_universe_spec, build_fixed_rebalance_universe_resolution

if TYPE_CHECKING:
    from config import AppConfig

    from .runtime import RuntimeContext


def _attach_universe_to_meta(ctx: RuntimeContext) -> None:
    resolution = ctx.universe_resolution
    meta = ctx.meta
    if resolution is None or not isinstance(meta, dict):
        return
    universe = resolution.to_dict()
    meta["universe"] = universe
    data_identity = meta.get("data_identity")
    if not isinstance(data_identity, dict):
        data_identity = {}
    if ctx.pit_snapshot is None:
        run_mode = getattr(getattr(ctx.cfg, "run", None), "run_mode", None)
        if (
            not resolution.spec.exclude_st
            or run_mode not in {"curve", "assess"}
            or resolution.source == "config.fixed_rebalance"
        ):
            return
        from core.panel.identity import panel_data_identity

        universe["metadata"]["st_filter_source"] = "panel.stock_name"
        data_identity["panel_identity_hash"] = panel_data_identity(ctx.cfg, verify_content=False)["identity_hash"]
        if isinstance(meta.get("data_manifest"), dict):
            data_identity["data_manifest"] = meta["data_manifest"]
    data_identity["universe_resolution"] = {
        key: universe.get(key) for key in ("source", "stock_count", "stock_code_hash", "metadata") if key in universe
    }
    meta["data_identity"] = data_identity


def _can_resolve_config_universe(cfg: AppConfig) -> bool:
    backtest = getattr(cfg, "backtest", None)
    return all(hasattr(backtest, attr) for attr in ("universe_prefixes", "exclude_bj", "exclude_st"))


def bind_runtime_universe(
    ctx: RuntimeContext, *, stock_code_list: Sequence[str] | None, fixed_rebalance: bool
) -> tuple[str, ...] | None:
    if fixed_rebalance:
        ctx.preparation.universe_resolution = build_fixed_rebalance_universe_resolution(cfg=ctx.cfg)
        _attach_universe_to_meta(ctx)
        return None

    pit_snapshot = ctx.pit_snapshot
    if pit_snapshot is not None:
        backtest = ctx.cfg.backtest
        provider = pit_snapshot.universe_provider()
        pit_codes = provider.candidate_codes(
            stock_codes=stock_code_list,
            prefixes=getattr(backtest, "universe_prefixes", ()) or (),
            exclude_bj=bool(getattr(backtest, "exclude_bj", False)),
        )
        if not pit_codes:
            raise ValueError("PIT universe resolves to no stock codes")
        ctx.preparation.universe_resolution = UniverseResolution(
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
    from backtest.runners.batch_support import resolve_backtest_universe

    resolution = resolve_backtest_universe(
        cfg=ctx.cfg, stock_code_list=stock_code_list, strategy_spec=ctx.strategy_spec
    )
    ctx.preparation.universe_resolution = resolution
    _attach_universe_to_meta(ctx)
    return tuple(resolution.stock_code_list)


__all__ = ["bind_runtime_universe"]
