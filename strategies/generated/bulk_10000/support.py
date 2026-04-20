from __future__ import annotations

from typing import Any, Mapping

import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from core.market_timing import read_index_cached
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails

from ._families_expansion import EXPANSION_FAMILIES
from ._families_price_volume import PRICE_VOLUME_FAMILIES
from ._families_reversal import REVERSAL_FAMILIES
from ._families_trend import TREND_FAMILIES
from ._indicators import ema, safe_score


FAMILY_HANDLERS = {}
FAMILY_HANDLERS.update(TREND_FAMILIES)
FAMILY_HANDLERS.update(REVERSAL_FAMILIES)
FAMILY_HANDLERS.update(EXPANSION_FAMILIES)
FAMILY_HANDLERS.update(PRICE_VOLUME_FAMILIES)


def _prepare(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out = normalize_columns(out)
    out = parse_trade_date(out)
    out = out.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(out)
    validate_required_columns(out)
    return out


def _make_build_time_ok(config: Mapping[str, Any]):
    timing = dict(config.get("timing") or {})
    use_timing = bool(config.get("use_index_timing", False)) and bool(timing.get("enabled", False))
    index_code = str(timing.get("index_code") or "000300.SH")
    fast = int(timing.get("fast") or 5)
    slow = max(fast + 2, int(timing.get("slow") or 20))
    rule = str(timing.get("rule") or "ma_cross")

    def build_time_ok(stock_code: str) -> pd.DataFrame:
        from config import get_config
        from data import compute_trade_date_offset

        cfg = get_config()
        start_date = str(cfg.backtest.start_time)
        end_date = str(cfg.backtest.end_time)
        offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
        if offset_days > 0:
            start_date, end_date = compute_trade_date_offset(
                start_date,
                end_date,
                offset_days,
                exchange=cfg.tushare.exchange,
                cal_start=cfg.tushare.trade_cal_start,
                cal_end=cfg.tushare.trade_cal_end,
                allow_clamp=True,
                stock_code=stock_code,
            )

        idx = read_index_cached(
            index_code,
            pd.DataFrame(),
            start_date=start_date,
            end_date=end_date,
            columns=["trade_date", "open", "high", "low", "close", "volume", "amount"],
        )
        if idx is None or idx.empty:
            raise ValueError(f"index data empty for timing filter: {index_code}")
        idx = idx.copy()
        idx["trade_date"] = pd.to_datetime(idx["trade_date"], errors="raise").dt.normalize()
        idx = idx.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        idx["close"] = pd.to_numeric(idx["close"], errors="raise")

        if not use_timing:
            idx["time_ok"] = True
            return idx[["trade_date", "time_ok"]]

        ema_fast = ema(idx["close"], fast)
        ema_slow = ema(idx["close"], slow)
        if rule == "slope":
            idx["time_ok"] = (idx["close"] > ema_slow) & (ema_slow > ema_slow.shift(3))
        elif rule == "momentum":
            idx["time_ok"] = (ema_fast > ema_slow) & (idx["close"].pct_change(fast) > 0.0)
        else:
            idx["time_ok"] = (ema_fast > ema_slow) & (idx["close"] > ema_slow)
        idx["time_ok"] = idx["time_ok"].fillna(False).astype(bool)
        return idx[["trade_date", "time_ok"]]

    return build_time_ok


def _make_trade_function(config: Mapping[str, Any], strategy_meta: Mapping[str, Any]):
    family = str(config["generated_family"])
    params = dict(config.get("params") or {})
    handler = FAMILY_HANDLERS[family]

    def trade_function(df: pd.DataFrame) -> pd.DataFrame:
        out = _prepare(df)
        buy_cond, sell_cond, score = handler(out, params)
        out["score"] = safe_score(score)
        buy_cond = pd.Series(buy_cond, index=out.index, copy=False).fillna(False)
        sell_cond = pd.Series(sell_cond, index=out.index, copy=False).fillna(False)
        out = apply_guardrails(out, buy_cond, sell_cond, strategy_meta["sort_spec"])
        return out

    return trade_function


def build_strategy(config: Mapping[str, Any]):
    cfg = dict(config)
    strategy_meta = {
        "sort_spec": ["-score"],
        "use_index_timing": bool(cfg.get("use_index_timing", False)),
        "use_board_timing": False,
        "board_index_codes": [],
        "require_board_member": False,
        "portfolio_num_j": int(cfg["portfolio_num_j"]),
        "portfolio_num_i": int(cfg["portfolio_num_i"]),
        "generated_batch": str(cfg.get("generated_batch") or "bulk_10000"),
        "generated_family": str(cfg["generated_family"]),
        "generated_title": str(cfg.get("generated_title") or cfg["generated_family"]),
        "generated_logic_tag": str(cfg.get("generated_logic_tag") or ""),
        "generated_regime_tag": str(cfg.get("generated_regime_tag") or ""),
        "generated_style_tag": str(cfg.get("generated_style_tag") or ""),
        "generated_variant_key": str(cfg.get("generated_variant_key") or ""),
        "generated_ordinal": int(cfg["generated_ordinal"]),
    }
    build_time_ok = _make_build_time_ok(cfg)
    trade_function = _make_trade_function(cfg, strategy_meta)
    return create_strategy_class(
        trade_function=trade_function,
        strategy_meta=strategy_meta,
        build_time_ok=build_time_ok,
        class_name=f"GeneratedStrategy{int(cfg['generated_ordinal']):05d}",
    )
