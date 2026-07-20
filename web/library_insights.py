"""Derived metrics and research diagnostics for cached library runs."""
from __future__ import annotations

import math
from collections import OrderedDict
from threading import RLock
from typing import Any

from web.cache_generation import WebCacheSnapshot
from web.library_analysis import (
    _analysis_diagnostic,
    _analysis_warning,
    _build_period_stats,
    _build_strategy_score,
    _build_trade_profile,
    _coerce_finite_float,
    _compute_market_state_from_nv_data,
    _correlation,
    _curve_max_drawdown,
    _daily_returns_from_points,
    _display_yyyymmdd,
    _drawdown_series_from_values,
    _extract_net_value_points,
    _extract_trade_holding_days,
    _extract_trade_pnl_values,
    _median,
    _record_date_key,
    _record_number,
    _record_text,
    _round_optional,
)
from web.library_catalog import (
    _build_strategy_version_summary,
    _diagnose_library_cache,
    _read_cached_meta_raw,
    _resolve_library_cache_context,
    _resolve_library_cache_snapshot,
    _snapshot_artifact_path,
    get_library_catalog,
)
from web.library_curves import (
    get_library_daily_holdings,
    get_library_market_state,
    get_library_net_value,
    get_library_position_changes,
    get_library_trades,
)
from web.library_metadata import (
    LIBRARY_ROOT,
    _library_strategy_source_issue,
    _normalize_yyyymmdd_text,
    _parse_strategy_config,
    _resolve_library_strategy_file,
    _strategy_config_parse_error,
)

_INSIGHT_CACHE_LIMIT = 64
_insight_cache_lock = RLock()
_strategy_analysis_cache: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
_enhanced_compare_cache: OrderedDict[tuple[tuple[str, str], ...], dict[str, Any]] = OrderedDict()


def _read_memory_cache(cache: OrderedDict, key: Any) -> Any:
    with _insight_cache_lock:
        value = cache.get(key)
        if value is not None:
            cache.move_to_end(key)
        return value


def _write_memory_cache(cache: OrderedDict, key: Any, value: Any) -> Any:
    with _insight_cache_lock:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > _INSIGHT_CACHE_LIMIT:
            cache.popitem(last=False)
    return value

def _add_trade_metrics(result: dict[str, Any], trades_data: Any) -> list[float]:
    trade_profile = _build_trade_profile(trades_data)
    if trade_profile:
        result["total_trades"] = trade_profile.get("record_count")
        result["win_rate"] = trade_profile.get("win_rate")
        result["profit_factor"] = trade_profile.get("profit_factor")
        result["avg_trade_return"] = trade_profile.get("avg_pnl")

    pnl_values = _extract_trade_pnl_values(trades_data)
    wins = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]
    if wins and losses:
        avg_win = sum(wins) / len(wins)
        avg_loss = abs(sum(losses) / len(losses))
        if avg_loss > 1e-12:
            result["profit_loss_ratio"] = round(avg_win / avg_loss, 6)

    holding_days = _extract_trade_holding_days(trades_data)
    if holding_days:
        result["avg_holding_days"] = round(sum(holding_days) / len(holding_days), 4)
        result["median_holding_days"] = round(_median([float(day) for day in holding_days]) or 0.0, 4)
    return pnl_values


def _drawdown_period_metrics(
    dates: list[str],
    nv_arr: list[float],
    dd_arr: list[float],
) -> dict[str, Any]:
    if not dd_arr:
        return {}

    max_dd_index = min(range(len(dd_arr)), key=lambda index: dd_arr[index])
    peak_index = 0
    peak_value = nv_arr[0]
    for index in range(max_dd_index + 1):
        if nv_arr[index] >= peak_value:
            peak_index = index
            peak_value = nv_arr[index]

    recovery_days: int | None = None
    recovery_date = ""
    for index in range(max_dd_index + 1, len(nv_arr)):
        if nv_arr[index] >= peak_value:
            recovery_days = index - max_dd_index
            recovery_date = _display_yyyymmdd(dates[index])
            break

    max_dd_days = 0
    current_dd_days = 0
    for drawdown in dd_arr:
        if drawdown < 0:
            current_dd_days += 1
            max_dd_days = max(max_dd_days, current_dd_days)
        else:
            current_dd_days = 0

    return {
        "max_drawdown_start_date": _display_yyyymmdd(dates[peak_index]),
        "max_drawdown_end_date": _display_yyyymmdd(dates[max_dd_index]),
        "max_dd_recovery_days": recovery_days,
        "max_dd_recovery_date": recovery_date,
        "max_dd_days": max_dd_days,
    }


def _add_return_metrics(
    result: dict[str, Any],
    points: list[dict[str, Any]],
    dates: list[str],
    nv_arr: list[float],
    dd_arr: list[float],
) -> None:
    interval_count = len(nv_arr) - 1
    if interval_count <= 0 or nv_arr[0] <= 0:
        return

    total_return_ratio = nv_arr[-1] / nv_arr[0]
    result["cum_return"] = round(total_return_ratio - 1.0, 6)
    ann_return = (total_return_ratio ** (250.0 / interval_count)) - 1.0
    result["ann_return"] = round(ann_return, 6)

    daily_rets = _daily_returns_from_points(points)
    if daily_rets:
        mean_r = sum(daily_rets) / len(daily_rets)
        variance = sum((value - mean_r) ** 2 for value in daily_rets) / len(daily_rets)
        std_r = math.sqrt(variance) if variance > 0 else 0.0
        if std_r > 1e-12:
            result["sharpe"] = round((mean_r / std_r) * math.sqrt(250), 4)
        else:
            result["sharpe"] = 0.0 if abs(mean_r) <= 1e-12 else None

    max_dd = min(dd_arr) if dd_arr else 0.0
    result["max_drawdown"] = round(max_dd, 6)
    result["calmar"] = round(ann_return / abs(max_dd), 4) if max_dd < 0 else None
    result.update(_drawdown_period_metrics(dates, nv_arr, dd_arr))


def _monthly_return_metrics(dates: list[str], nv_arr: list[float]) -> dict[str, Any]:
    if len(nv_arr) <= 20:
        return {}

    monthly: dict[str, dict[str, float]] = {}
    previous_nv = nv_arr[0]
    previous_month = dates[0][:6]
    for index in range(1, len(dates)):
        current_month = dates[index][:6]
        if current_month == previous_month:
            continue
        value = (nv_arr[index - 1] / previous_nv - 1.0) if previous_nv > 0 else 0.0
        monthly.setdefault(previous_month[:4], {})[previous_month[4:6]] = round(value, 6)
        previous_nv = nv_arr[index - 1]
        previous_month = current_month

    value = (nv_arr[-1] / previous_nv - 1.0) if previous_nv > 0 else 0.0
    monthly.setdefault(previous_month[:4], {})[previous_month[4:6]] = round(value, 6)
    monthly_trend = [
        {"period": f"{year}-{month}", "return": monthly_return}
        for year, month_map in sorted(monthly.items(), key=lambda item: item[0])
        for month, monthly_return in sorted(month_map.items(), key=lambda item: item[0])
    ]
    return {"monthly_returns": monthly, "monthly_trend": monthly_trend[-12:]}


def _pnl_metrics(pnl_values: list[float]) -> dict[str, Any]:
    if not pnl_values:
        return {}

    edges = [-1e9, -0.10, -0.05, -0.02, 0.0, 0.02, 0.05, 0.10, 1e9]
    labels = ["<-10%", "-10~-5%", "-5~-2%", "-2~0%", "0~2%", "2~5%", "5~10%", ">10%"]
    counts = [0] * len(labels)
    for value in pnl_values:
        for index in range(len(edges) - 1):
            if edges[index] <= value < edges[index + 1]:
                counts[index] += 1
                break

    max_win_streak = max_loss_streak = 0
    current_win = current_loss = 0
    for value in pnl_values:
        if value > 0:
            current_win += 1
            current_loss = 0
        elif value < 0:
            current_loss += 1
            current_win = 0
        else:
            current_win = current_loss = 0
        max_win_streak = max(max_win_streak, current_win)
        max_loss_streak = max(max_loss_streak, current_loss)
    return {
        "pnl_distribution": {"labels": labels, "counts": counts},
        "max_win_streak": max_win_streak,
        "max_loss_streak": max_loss_streak,
    }


def compute_derived_metrics(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None = None,
) -> dict[str, Any] | None:
    """Compute return, drawdown, monthly, and trade metrics from one cache snapshot."""
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return None
    nv_data = get_library_net_value(name, snapshot=snapshot)
    trades_data = get_library_trades(name, snapshot=snapshot)
    if not nv_data or "net_value" not in nv_data:
        return None

    points = _extract_net_value_points(nv_data)
    if len(points) < 2:
        return None
    dates = [str(point["date_key"]) for point in points]
    nv_arr = [float(point["net_value"]) for point in points]
    dd_arr = _drawdown_series_from_values(nv_arr)
    result: dict[str, Any] = {}
    pnl_values = _add_trade_metrics(result, trades_data)
    _add_return_metrics(result, points, dates, nv_arr, dd_arr)
    result.update(_monthly_return_metrics(dates, nv_arr))
    result.update(_pnl_metrics(pnl_values))

    return result


# ---------------------------------------------------------------------------
# 研究分析 / 导出 / 治理
# ---------------------------------------------------------------------------





















































def compute_library_strategy_analysis(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None = None,
) -> dict[str, Any] | None:
    """基于本地缓存生成可复现的策略研究诊断，不依赖数据库。"""
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return None
    cache_key = (name, snapshot.generation_id)
    cached_analysis = _read_memory_cache(_strategy_analysis_cache, cache_key)
    if cached_analysis is not None:
        return cached_analysis
    nv_data = get_library_net_value(name, snapshot=snapshot)
    if not isinstance(nv_data, dict):
        return None
    points = _extract_net_value_points(nv_data)
    if len(points) < 2:
        return None

    values = [float(point["net_value"]) for point in points]
    daily_returns = _daily_returns_from_points(points)
    cum_return = values[-1] / values[0] - 1.0 if values[0] > 0 else 0.0
    max_drawdown = _curve_max_drawdown(values)
    metrics = compute_derived_metrics(name, snapshot=snapshot) or {}
    trades_data = get_library_trades(name, snapshot=snapshot)
    holdings_data = get_library_daily_holdings(name, snapshot=snapshot)
    trade_profile = _build_trade_profile(trades_data)

    holding_dates = holdings_data.get("dates") if isinstance(holdings_data, dict) else []
    holding_date_count = len(holding_dates) if isinstance(holding_dates, list) else 0
    coverage_ratio = holding_date_count / len(points) if points else 0.0

    warnings: list[dict[str, str]] = []
    if len(points) < 60:
        warnings.append(_analysis_warning("sample_less_60_days", "净值样本少于 60 个交易日"))
    if trade_profile["record_count"] < 10:
        warnings.append(_analysis_warning("trade_count_less_10", "交易记录少于 10 条"))
    if trade_profile["record_count"] > 0 and trade_profile["pnl_sample_count"] == 0:
        warnings.append(_analysis_warning("missing_trade_pnl", "交易记录缺少可识别盈亏字段"))
    if holding_date_count == 0:
        warnings.append(_analysis_warning("missing_daily_holdings", "缺少每日持仓缓存"))
    elif coverage_ratio < 0.8:
        warnings.append(_analysis_warning("low_holding_coverage", "每日持仓覆盖率低于 80%"))

    monthly_stats = _build_period_stats(points, period="month", limit=24)
    yearly_stats = _build_period_stats(points, period="year")
    quarterly_stats = _build_period_stats(points, period="quarter", limit=12)
    positive_months = sum(1 for item in monthly_stats if (item.get("return") or 0) > 0)
    positive_month_ratio = positive_months / len(monthly_stats) if monthly_stats else None
    positive_day_ratio = (
        sum(1 for value in daily_returns if value > 0) / len(daily_returns)
        if daily_returns else None
    )
    market_state = get_library_market_state(
        name,
        snapshot=snapshot,
    ) or _compute_market_state_from_nv_data(nv_data, name=name)

    ann_return = _coerce_finite_float(metrics.get("ann_return"))
    sharpe = _coerce_finite_float(metrics.get("sharpe"))
    calmar = _coerce_finite_float(metrics.get("calmar"))
    win_rate = _coerce_finite_float(trade_profile.get("win_rate"))
    concentration = _coerce_finite_float(trade_profile.get("profit_concentration"))

    diagnostics: list[dict[str, str]] = []
    if warnings:
        diagnostics.append(_analysis_diagnostic(
            "small_sample",
            "样本偏少",
            "warning",
            "研究结论应以扩大回测区间或增加交易样本后再确认。",
        ))
    if cum_return < 0:
        diagnostics.append(_analysis_diagnostic(
            "negative_return",
            "累计收益为负",
            "danger",
            "当前有效缓存区间内策略净值低于起始水平。",
        ))
    if abs(max_drawdown) >= 0.25:
        diagnostics.append(_analysis_diagnostic(
            "high_drawdown",
            "回撤偏高",
            "danger",
            "最大回撤超过 25%，需要复核仓位、止损或择时约束。",
        ))
    if sharpe is not None and sharpe < 0.5:
        diagnostics.append(_analysis_diagnostic(
            "low_sharpe",
            "风险调整收益偏弱",
            "warning",
            "夏普比率低于 0.5，净值波动质量不足。",
        ))
    if win_rate is not None and win_rate < 0.45:
        diagnostics.append(_analysis_diagnostic(
            "low_win_rate",
            "胜率偏低",
            "warning",
            "可识别盈亏样本胜率低于 45%，建议复核买卖点与过滤条件。",
        ))
    if concentration is not None and concentration >= 0.8 and trade_profile["pnl_sample_count"] >= 5:
        diagnostics.append(_analysis_diagnostic(
            "profit_concentration",
            "盈利集中",
            "warning",
            "前 20% 盈利交易贡献超过 80%，需要验证收益是否依赖少数样本。",
        ))
    if positive_month_ratio is not None and positive_month_ratio < 0.45 and len(monthly_stats) >= 4:
        diagnostics.append(_analysis_diagnostic(
            "low_positive_month_ratio",
            "月度稳定性不足",
            "warning",
            "最近月度样本中正收益月份占比低于 45%。",
        ))
    if market_state:
        trend_states = market_state.get("states", {}).get("trend", [])
        bear_state = next((item for item in trend_states if isinstance(item, dict) and item.get("state") == "bear"), None)
        if isinstance(bear_state, dict) and (bear_state.get("day_count") or 0) >= 10 and (bear_state.get("return") or 0) < -0.08:
            diagnostics.append(_analysis_diagnostic(
                "bear_market_weakness",
                "下跌市承压",
                "warning",
                "市场状态切片显示下跌市样本收益低于 -8%，需复核防守条件。",
            ))

    score = _build_strategy_score(
        cum_return=cum_return,
        max_drawdown=max_drawdown,
        ann_return=ann_return,
        sharpe=sharpe,
        calmar=calmar,
        win_rate=win_rate,
        concentration=concentration,
        positive_day_ratio=positive_day_ratio,
        positive_month_ratio=positive_month_ratio,
        date_count=len(points),
        trade_count=trade_profile["record_count"],
        holding_coverage=coverage_ratio,
        market_state=market_state,
    )

    result = {
        "name": name,
        "score": score,
        "sample_quality": {
            "start_date": points[0]["date"],
            "end_date": points[-1]["date"],
            "date_count": len(points),
            "daily_return_count": len(daily_returns),
            "trade_count": trade_profile["record_count"],
            "trade_pnl_sample_count": trade_profile["pnl_sample_count"],
            "holding_date_count": holding_date_count,
            "holding_coverage": round(coverage_ratio, 6),
            "warnings": warnings,
        },
        "return_profile": {
            "cum_return": round(cum_return, 6),
            "ann_return": round(ann_return, 6) if ann_return is not None else None,
            "max_drawdown": round(max_drawdown, 6),
            "sharpe": round(sharpe, 4) if sharpe is not None else None,
            "calmar": round(calmar, 4) if calmar is not None else None,
            "positive_day_ratio": round(positive_day_ratio, 6) if positive_day_ratio is not None else None,
            "positive_month_ratio": round(positive_month_ratio, 6) if positive_month_ratio is not None else None,
        },
        "trade_profile": trade_profile,
        "period_stats": {
            "yearly": yearly_stats,
            "quarterly": quarterly_stats,
            "monthly": monthly_stats,
        },
        "market_state": market_state,
        "diagnostics": diagnostics,
    }
    return _write_memory_cache(_strategy_analysis_cache, cache_key, result)


def compute_library_market_state_analysis(name: str) -> dict[str, Any] | None:
    snapshot = _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return None
    cached = get_library_market_state(name, snapshot=snapshot)
    if isinstance(cached, dict):
        return cached
    nv_data = get_library_net_value(name, snapshot=snapshot)
    if not isinstance(nv_data, dict):
        return None
    return _compute_market_state_from_nv_data(nv_data, name=name)








def _new_holding_review_stock(code: str) -> dict[str, Any]:
    return {
        "code": code,
        "name": "",
        "holding_days": 0,
        "first_date": "",
        "last_date": "",
        "max_holding_value": 0.0,
        "latest_holding_value": None,
        "latest_unrealized_pnl": None,
        "avg_position_ratio_sum": 0.0,
        "avg_position_ratio_count": 0,
        "realized_pnl": None,
        "realized_return_sum": 0.0,
        "trade_count": 0,
    }


def _accumulate_holding_review_row(
    item: dict[str, Any],
    row: dict[str, Any],
    *,
    date_key: str,
    is_latest: bool,
) -> None:
    if not item["name"]:
        item["name"] = str(row.get("name") or row.get("stock_name") or "").strip()
    display_date = _display_yyyymmdd(date_key)
    item["holding_days"] += 1
    item["first_date"] = item["first_date"] or display_date
    item["last_date"] = display_date

    holding_value = _coerce_finite_float(row.get("holding_value"))
    if holding_value is not None:
        item["max_holding_value"] = max(float(item["max_holding_value"]), holding_value)
        if is_latest:
            item["latest_holding_value"] = holding_value

    unrealized = _coerce_finite_float(row.get("unrealized_pnl"))
    if unrealized is not None and is_latest:
        item["latest_unrealized_pnl"] = unrealized

    ratio_value = (
        row.get("effective_position_ratio")
        if row.get("effective_position_ratio") is not None
        else row.get("utilization_rate")
    )
    ratio = _coerce_finite_float(ratio_value)
    if ratio is not None:
        item["avg_position_ratio_sum"] += ratio
        item["avg_position_ratio_count"] += 1


def _collect_holding_review_holdings(
    holdings_by_date: Any,
    summary_by_date: Any,
    *,
    latest_portfolio_date: str,
) -> tuple[dict[str, dict[str, Any]], list[int], list[float]]:
    stock_map: dict[str, dict[str, Any]] = {}
    daily_holding_counts: list[int] = []
    daily_position_ratios: list[float] = []
    if not isinstance(holdings_by_date, dict):
        return stock_map, daily_holding_counts, daily_position_ratios

    for date_key in sorted(holdings_by_date, key=str.casefold):
        rows = holdings_by_date.get(date_key)
        if not isinstance(rows, list):
            continue
        daily_holding_counts.append(len(rows))
        summary = summary_by_date.get(date_key) if isinstance(summary_by_date, dict) else None
        if isinstance(summary, dict):
            asset = _coerce_finite_float(summary.get("asset"))
            position_value = _coerce_finite_float(summary.get("position_value"))
            if asset is not None and asset > 0 and position_value is not None:
                daily_position_ratios.append(position_value / asset)

        is_latest = _normalize_yyyymmdd_text(date_key) == latest_portfolio_date
        for row in rows:
            if not isinstance(row, dict):
                continue
            code = str(row.get("code") or row.get("stock_code") or "").strip()
            if not code:
                continue
            item = stock_map.setdefault(code, _new_holding_review_stock(code))
            _accumulate_holding_review_row(
                item,
                row,
                date_key=date_key,
                is_latest=is_latest,
            )
    return stock_map, daily_holding_counts, daily_position_ratios


def _collect_holding_review_trades(
    trade_records: list[Any],
    execution_records: list[Any],
    stock_map: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], int, list[dict[str, Any]]]:
    daily_trade_map: dict[str, dict[str, Any]] = {}
    risk_event_count = 0
    top_trade_candidates: list[dict[str, Any]] = []

    for record in trade_records + execution_records:
        if not isinstance(record, dict):
            continue
        code = _record_text(record, ("code", "stock_code", "股票代码", "证券代码", "代码"))
        side = _record_text(record, ("side", "方向", "买卖", "操作", "action")).lower()
        if not side and _record_text(record, ("卖出日", "卖出日期")):
            side = "sell"
        source = _record_text(record, ("source", "来源", "reason", "原因", "note", "备注"))
        is_risk_event = "risk" in source.lower() or "风控" in source
        risk_event_count += int(is_risk_event)

        date_key = _record_date_key(record)
        if date_key:
            daily = daily_trade_map.setdefault(
                date_key,
                {
                    "date": _display_yyyymmdd(date_key),
                    "trade_count": 0,
                    "buy_count": 0,
                    "sell_count": 0,
                    "risk_count": 0,
                },
            )
            daily["trade_count"] += 1
            daily["buy_count"] += int("buy" in side or "买" in side)
            daily["sell_count"] += int("sell" in side or "卖" in side)
            daily["risk_count"] += int(is_risk_event)

        realized_pnl = _record_number(
            record,
            ("realized_pnl", "realized_profit", "已实现盈亏", "现金盈亏"),
        )
        return_rate = _record_number(
            record,
            ("return_pct", "收益率", "收益", "盈亏", "pnl", "profit_loss"),
        )
        if code:
            item = stock_map.setdefault(code, _new_holding_review_stock(code))
            name_text = _record_text(
                record,
                ("name", "stock_name", "股票名称", "证券名称", "名称"),
            )
            if name_text and not item["name"]:
                item["name"] = name_text
            item["trade_count"] += 1
            if realized_pnl is not None:
                item["realized_pnl"] = float(item["realized_pnl"] or 0.0) + realized_pnl
            if return_rate is not None:
                item["realized_return_sum"] += return_rate

        if realized_pnl is not None or return_rate is not None:
            top_trade_candidates.append(
                {
                    "date": _display_yyyymmdd(date_key) if date_key else "",
                    "code": code,
                    "name": _record_text(
                        record,
                        ("name", "stock_name", "股票名称", "证券名称", "名称"),
                    ),
                    "side": side,
                    "realized_pnl": _round_optional(realized_pnl, 6),
                    "return_rate": _round_optional(return_rate, 6),
                }
            )

    return daily_trade_map, risk_event_count, top_trade_candidates


def _build_holding_review_stocks(
    stock_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    stocks: list[dict[str, Any]] = []
    for item in stock_map.values():
        avg_ratio = (
            item["avg_position_ratio_sum"] / item["avg_position_ratio_count"]
            if item["avg_position_ratio_count"]
            else None
        )
        realized_pnl = _coerce_finite_float(item["realized_pnl"])
        unrealized_pnl = _coerce_finite_float(item["latest_unrealized_pnl"])
        total_pnl = (
            float(realized_pnl or 0.0) + float(unrealized_pnl or 0.0)
            if realized_pnl is not None or unrealized_pnl is not None
            else None
        )
        stocks.append(
            {
                "code": item["code"],
                "name": item["name"],
                "holding_days": item["holding_days"],
                "first_date": item["first_date"],
                "last_date": item["last_date"],
                "max_holding_value": round(float(item["max_holding_value"]), 2),
                "latest_holding_value": _round_optional(item["latest_holding_value"], 2),
                "latest_unrealized_pnl": _round_optional(item["latest_unrealized_pnl"], 2),
                "realized_pnl": _round_optional(realized_pnl, 6),
                "realized_return_sum": round(float(item["realized_return_sum"]), 6),
                "total_pnl": _round_optional(total_pnl, 6),
                "trade_count": item["trade_count"],
                "avg_position_ratio": round(avg_ratio, 6) if avg_ratio is not None else None,
            }
        )
    stocks.sort(
        key=lambda item: (
            -abs(float(item.get("total_pnl") or 0.0)),
            str(item.get("code") or "").casefold(),
        )
    )
    return stocks


def compute_library_holding_trade_review(name: str) -> dict[str, Any] | None:
    snapshot = _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return None
    holdings_data = get_library_daily_holdings(name, snapshot=snapshot)
    trades_data = get_library_trades(name, snapshot=snapshot)
    if not isinstance(holdings_data, dict) and not isinstance(trades_data, dict):
        return None

    holdings_by_date = holdings_data.get("holdings_by_date") if isinstance(holdings_data, dict) else {}
    summary_by_date = holdings_data.get("summary_by_date") if isinstance(holdings_data, dict) else {}
    dates = holdings_data.get("dates") if isinstance(holdings_data, dict) else []
    safe_dates = [str(item) for item in dates] if isinstance(dates, list) else []
    latest_portfolio_date = max(
        (_normalize_yyyymmdd_text(item) for item in safe_dates),
        default="",
    )
    if not latest_portfolio_date and isinstance(holdings_by_date, dict):
        latest_portfolio_date = max(
            (_normalize_yyyymmdd_text(item) for item in holdings_by_date),
            default="",
        )

    stock_map, daily_holding_counts, daily_position_ratios = _collect_holding_review_holdings(
        holdings_by_date,
        summary_by_date,
        latest_portfolio_date=latest_portfolio_date,
    )

    raw_trade_records = trades_data.get("records") if isinstance(trades_data, dict) else []
    raw_execution_records = (
        trades_data.get("execution_records") if isinstance(trades_data, dict) else []
    )
    trade_records = raw_trade_records if isinstance(raw_trade_records, list) else []
    execution_records = raw_execution_records if isinstance(raw_execution_records, list) else []
    daily_trade_map, risk_event_count, top_trade_candidates = _collect_holding_review_trades(
        trade_records,
        execution_records,
        stock_map,
    )

    stocks = _build_holding_review_stocks(stock_map)
    daily_trade_rows = [daily_trade_map[key] for key in sorted(daily_trade_map, key=str.casefold)]
    top_trade_candidates.sort(
        key=lambda item: max(
            abs(float(item.get("realized_pnl") or 0.0)),
            abs(float(item.get("return_rate") or 0.0)),
        ),
        reverse=True,
    )
    position_changes = get_library_position_changes(name, snapshot=snapshot) or []
    return {
        "name": name,
        "overview": {
            "holding_date_count": len(safe_dates) or len(daily_holding_counts),
            "unique_stock_count": len(stock_map),
            "avg_holding_count": (
                round(sum(daily_holding_counts) / len(daily_holding_counts), 4)
                if daily_holding_counts
                else None
            ),
            "max_holding_count": max(daily_holding_counts) if daily_holding_counts else None,
            "avg_position_ratio": (
                round(sum(daily_position_ratios) / len(daily_position_ratios), 6)
                if daily_position_ratios
                else None
            ),
            "max_position_ratio": (
                round(max(daily_position_ratios), 6)
                if daily_position_ratios
                else None
            ),
            "trade_record_count": len(trade_records),
            "execution_record_count": len(execution_records),
            "risk_event_count": risk_event_count,
            "position_change_count": (
                len(position_changes) if isinstance(position_changes, list) else 0
            ),
        },
        "stocks": stocks[:200],
        "top_trades": top_trade_candidates[:50],
        "daily_trades": daily_trade_rows[-120:],
        "position_changes": (
            position_changes[:200] if isinstance(position_changes, list) else []
        ),
    }




def compute_enhanced_compare(names: list[str]) -> dict[str, Any] | None:
    normalized: list[str] = []
    for raw in names:
        name = str(raw or "").strip()
        if name and name not in normalized:
            normalized.append(name)
    if len(normalized) < 2:
        return None

    snapshots_by_name = {
        name: _resolve_library_cache_snapshot(name)
        for name in normalized
    }
    compare_cache_key = tuple(
        (name, snapshot.generation_id if snapshot is not None else "")
        for name, snapshot in snapshots_by_name.items()
    )
    cached_compare = _read_memory_cache(_enhanced_compare_cache, compare_cache_key)
    if cached_compare is not None:
        return cached_compare

    catalog_items = {str(item.get("name")): item for item in get_library_catalog().get("items", []) if isinstance(item, dict)}
    return_maps: dict[str, dict[str, float]] = {}
    strategies: list[dict[str, Any]] = []
    for name in normalized:
        snapshot = snapshots_by_name[name]
        if snapshot is None:
            continue
        nv_data = get_library_net_value(name, snapshot=snapshot)
        if not isinstance(nv_data, dict):
            continue
        points = _extract_net_value_points(nv_data)
        if len(points) < 2:
            continue
        returns_by_date: dict[str, float] = {}
        for index in range(1, len(points)):
            prev = float(points[index - 1]["net_value"])
            cur = float(points[index]["net_value"])
            if prev > 0:
                returns_by_date[str(points[index]["date_key"])] = cur / prev - 1.0
        analysis = compute_library_strategy_analysis(name, snapshot=snapshot) or {}
        score = analysis.get("score") if isinstance(analysis, dict) else {}
        return_profile = analysis.get("return_profile") if isinstance(analysis, dict) else {}
        trade_profile = analysis.get("trade_profile") if isinstance(analysis, dict) else {}
        market_state = analysis.get("market_state") if isinstance(analysis, dict) else None
        trend_states = market_state.get("states", {}).get("trend", []) if isinstance(market_state, dict) else []
        item = catalog_items.get(name, {})
        row = {
            "name": name,
            "title": item.get("title") or name,
            "score": score.get("value") if isinstance(score, dict) else None,
            "grade": score.get("grade") if isinstance(score, dict) else "",
            "cum_return": return_profile.get("cum_return") if isinstance(return_profile, dict) else item.get("cum_return"),
            "ann_return": return_profile.get("ann_return") if isinstance(return_profile, dict) else None,
            "max_drawdown": return_profile.get("max_drawdown") if isinstance(return_profile, dict) else item.get("max_drawdown"),
            "sharpe": return_profile.get("sharpe") if isinstance(return_profile, dict) else None,
            "calmar": return_profile.get("calmar") if isinstance(return_profile, dict) else None,
            "positive_month_ratio": return_profile.get("positive_month_ratio") if isinstance(return_profile, dict) else None,
            "win_rate": trade_profile.get("win_rate") if isinstance(trade_profile, dict) else item.get("win_rate"),
            "trade_count": trade_profile.get("record_count") if isinstance(trade_profile, dict) else item.get("trade_count"),
            "market_states": trend_states,
        }
        strategies.append(row)
        return_maps[name] = returns_by_date

    if len(strategies) < 2:
        return None

    matrix: list[list[float | None]] = []
    for left in strategies:
        row: list[float | None] = []
        for right in strategies:
            left_map = return_maps.get(str(left["name"]), {})
            right_map = return_maps.get(str(right["name"]), {})
            common_dates = sorted(set(left_map) & set(right_map), key=str.casefold)
            corr = _correlation(
                [left_map[date] for date in common_dates],
                [right_map[date] for date in common_dates],
            )
            row.append(corr)
        matrix.append(row)

    common_dates = sorted(set.intersection(*(set(return_maps[name]) for name in return_maps)), key=str.casefold) if return_maps else []
    equal_weight_values = [1.0]
    for date in common_dates:
        day_returns = [return_maps[name][date] for name in return_maps if date in return_maps[name]]
        if day_returns:
            equal_weight_values.append(equal_weight_values[-1] * (1.0 + sum(day_returns) / len(day_returns)))
    rankings = sorted(
        strategies,
        key=lambda item: (
            -float(item.get("score") if item.get("score") is not None else -1.0),
            -float(item.get("cum_return") if item.get("cum_return") is not None else -999.0),
            str(item.get("name") or "").casefold(),
        ),
    )
    result = {
        "names": [item["name"] for item in strategies],
        "strategies": strategies,
        "rankings": rankings,
        "correlation_matrix": {
            "names": [item["name"] for item in strategies],
            "values": matrix,
        },
        "equal_weight": {
            "dates": [_display_yyyymmdd(date) for date in common_dates],
            "net_value": [round(value, 6) for value in equal_weight_values[1:]],
        },
        "best": {
            "score": rankings[0] if rankings else None,
            "return": max(
                strategies,
                key=lambda item: float(
                    item.get("cum_return") if item.get("cum_return") is not None else -999.0
                ),
            ),
            "drawdown": min(
                strategies,
                key=lambda item: abs(
                    float(
                        item.get("max_drawdown")
                        if item.get("max_drawdown") is not None
                        else 999.0
                    )
                ),
            ),
        },
    }
    return _write_memory_cache(_enhanced_compare_cache, compare_cache_key, result)


_LIBRARY_HEALTH_ERROR_ISSUES = frozenset(
    {
        "missing_config",
        "missing_strategy_module",
        "invalid_config",
        "external_module_reference",
        "strategy_file_not_found",
    }
)


def _library_health_status(issues: list[str]) -> str:
    if any(issue in _LIBRARY_HEALTH_ERROR_ISSUES for issue in issues):
        return "error"
    return "warning" if issues else "ok"


def get_library_health() -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    if not LIBRARY_ROOT.is_dir():
        return {
            "overview": {
                "total": 0,
                "ok": 0,
                "warning": 0,
                "error": 0,
                "valid_cache": 0,
                "invalid_cache": 0,
                "failed_cache": 0,
                "missing_cache": 0,
            },
            "items": entries,
        }

    for directory in sorted(LIBRARY_ROOT.iterdir(), key=lambda path: path.name.casefold()):
        if not directory.is_dir() or directory.name.startswith(("_", ".")):
            continue
        cfg_path = directory / "config.ini"
        issues: list[str] = []
        cfg = {}
        config_error = _strategy_config_parse_error(cfg_path) if cfg_path.is_file() else ""
        if not config_error and cfg_path.is_file():
            cfg = _parse_strategy_config(cfg_path)
        module = str(cfg.get("strategy.module") or "").strip()
        if not cfg_path.is_file():
            issues.append("missing_config")
        elif config_error:
            issues.append("invalid_config")
        else:
            source_issue = _library_strategy_source_issue(directory, module)
            if source_issue:
                issues.append(source_issue)

        snapshot, generation_diag = _resolve_library_cache_context(directory.name)
        diag = _diagnose_library_cache(
            directory.name,
            snapshot=snapshot,
            generation_diag=generation_diag,
        )
        cache_status = str(diag.get("cache_status") or "missing")
        cache_reason = str(diag.get("cache_reason") or "")
        if cache_status == "missing":
            issues.append("missing_cache")
        elif cache_status == "invalid":
            issues.append("invalid_cache")
        elif cache_status == "failed":
            issues.append("failed_cache")
        elif cache_status == "valid":
            for filename, issue in (
                ("net_value.json", "missing_net_value"),
                ("trades.json", "missing_trades"),
                ("daily_holdings.json", "missing_daily_holdings"),
            ):
                artifact_path = (
                    _snapshot_artifact_path(snapshot, filename)
                    if snapshot is not None
                    else None
                )
                if artifact_path is None or not artifact_path.is_file():
                    issues.append(issue)

        status = _library_health_status(issues)

        entries.append({
            "name": directory.name,
            "status": status,
            "module": module,
            **_build_strategy_version_summary(
                directory,
                cfg,
                source_path=_resolve_library_strategy_file(directory, module),
                cached_meta=(
                    _read_cached_meta_raw(directory.name, snapshot=snapshot)
                    if snapshot is not None
                    else None
                ),
                cache_status=cache_status,
            ),
            "cache_status": cache_status,
            "cache_reason": cache_reason,
            "cache_generation_id": diag.get("cache_generation_id") or "",
            "cache_artifact_count": int(diag.get("cache_artifact_count") or 0),
            "cache_size_bytes": int(diag.get("cache_size_bytes") or 0),
            "issues": issues,
            "cache_actual_start_time": diag.get("cache_actual_start_time") or "",
            "cache_actual_end_time": diag.get("cache_actual_end_time") or "",
            "cache_date_source": diag.get("cache_date_source") or "",
        })

    overview = {
        "total": len(entries),
        "ok": sum(1 for item in entries if item["status"] == "ok"),
        "warning": sum(1 for item in entries if item["status"] == "warning"),
        "error": sum(1 for item in entries if item["status"] == "error"),
        "valid_cache": sum(1 for item in entries if item["cache_status"] == "valid"),
        "invalid_cache": sum(1 for item in entries if item["cache_status"] == "invalid"),
        "failed_cache": sum(1 for item in entries if item["cache_status"] == "failed"),
        "missing_cache": sum(1 for item in entries if item["cache_status"] == "missing"),
    }
    return {"overview": overview, "items": entries}
