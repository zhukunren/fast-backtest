"""Render final run summaries and attach their result metadata."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

import pandas as pd

from backtest.reporting.benchmark import build_benchmark_curves_from_net_value_payload
from backtest.reporting.market_state import compute_market_state_from_net_value_payload, summarize_market_state_payload
from backtest.result import AssessPayload, CurvePayload, RunResult
from core.enums import RunMode

from .runtime import RuntimeContext

_UNIVERSE_PREFIX_LABELS = {
    "300": "创业板",
    "301": "创业板",
    "688": "科创板",
    "689": "科创板",
    "8": "北交所",
    "4": "北交所",
}


@dataclass(frozen=True, slots=True)
class AssessSummaryMetrics:
    stock_count: int
    trade_count: int
    avg_rate: float
    win_rate: float
    unweighted_avg: float | None
    stock_equal_avg: float | None
    topn_trade_count: int
    topn_avg: float
    topn_win_rate: float


def _numeric_column(summary_df: pd.DataFrame, name: str) -> pd.Series:
    if name not in summary_df.columns:
        return pd.Series(index=summary_df.index, dtype="float64")
    return pd.to_numeric(summary_df[name], errors="coerce")


def _weighted_average(summary_df: pd.DataFrame, avg_col: str, counts: pd.Series) -> float | None:
    if avg_col not in summary_df.columns or counts.isna().all():
        return None
    denom = float(counts.sum())
    if denom <= 0:
        return 0.0
    return float((_numeric_column(summary_df, avg_col) * counts).sum() / denom)


def build_assess_summary_metrics(summary_df: pd.DataFrame | None) -> AssessSummaryMetrics | None:
    if summary_df is None or summary_df.empty:
        return None

    assessed_stocks = _numeric_column(summary_df, "评估股票数")
    stock_count = int(assessed_stocks.sum()) if "评估股票数" in summary_df else len(summary_df)
    traded_stocks = _numeric_column(summary_df, "交易股票数").fillna(assessed_stocks)
    trade_count = _numeric_column(summary_df, "交易笔数").sum()
    positive_trade_count = _numeric_column(summary_df, "收益率为正的交易笔数").sum()
    trade_mul = _numeric_column(summary_df, "单笔平均收益率*交易笔数").sum()
    topn_counts = _numeric_column(summary_df, "TopN后交易段交易笔数")
    topn_trade_count = topn_counts.sum()
    # Older summaries can carry just a rate. Prefer exact win counts wherever they exist.
    topn_wins = _numeric_column(summary_df, "TopN后交易段收益率为正的交易笔数").fillna(
        _numeric_column(summary_df, "TopN后交易段胜率") * topn_counts
    )

    avg_rate = trade_mul / trade_count if trade_count else 0.0
    win_rate = positive_trade_count / trade_count if trade_count else 0.0

    return AssessSummaryMetrics(
        stock_count=stock_count,
        trade_count=int(trade_count),
        avg_rate=avg_rate,
        win_rate=win_rate,
        unweighted_avg=_weighted_average(
            summary_df, "未加权平均每笔收益率", _numeric_column(summary_df, "未加权交易笔数")
        ),
        stock_equal_avg=_weighted_average(summary_df, "按股票等权平均单笔收益率", traded_stocks),
        topn_trade_count=int(topn_trade_count),
        topn_avg=_weighted_average(summary_df, "TopN后交易段平均每笔收益率", topn_counts) or 0.0,
        topn_win_rate=float(topn_wins.sum() / topn_trade_count) if topn_trade_count else 0.0,
    )


def build_assess_summary_lines(summary_df: pd.DataFrame | None) -> list[str]:
    metrics = build_assess_summary_metrics(summary_df)
    if metrics is None:
        return []

    lines = [
        f"评估股票数: {metrics.stock_count}",
        f"总交易笔数: {metrics.trade_count}",
        f"平均单笔收益率: {metrics.avg_rate * 100:.2f}%",
    ]
    if metrics.unweighted_avg is not None:
        lines.append(f"未加权平均单笔收益率: {metrics.unweighted_avg * 100:.2f}%")
    if metrics.stock_equal_avg is not None:
        lines.append(f"按股票等权平均单笔收益率: {metrics.stock_equal_avg * 100:.2f}%")
    lines.append(f"胜率: {metrics.win_rate * 100:.2f}%")
    if metrics.topn_trade_count > 0:
        lines.extend(
            [
                f"TopN后交易段交易笔数: {metrics.topn_trade_count}",
                f"TopN后交易段平均每笔收益率: {metrics.topn_avg * 100:.2f}%",
                f"TopN后交易段胜率: {metrics.topn_win_rate * 100:.2f}%",
            ]
        )
    return lines


def build_curve_summary_lines(
    *, result: RunResult, diagnostic_path, diagnostic_report: dict[str, Any] | None
) -> list[str]:
    payload = result.payload
    if not isinstance(payload, CurvePayload) or payload.metrics is None:
        return []
    metrics = payload.metrics

    lines: list[str] = []
    if result.request.signal_stock_count > 0:
        lines.append(f"出现买入信号的股票数量: {result.request.signal_stock_count}")
    lines.extend(
        [f"累计收益率: {(metrics.final_net_value - 1) * 100:.2f}%", f"最大回撤: {metrics.max_drawdown * 100:.2f}%"]
    )
    if metrics.actual_segment_trade_count > 0:
        lines.extend(
            [
                f"实际交易段交易笔数: {metrics.actual_segment_trade_count}",
                f"实际交易段平均每笔收益率: {metrics.actual_segment_avg_trade_return * 100:.2f}%",
                f"实际交易段胜率: {metrics.actual_segment_win_rate * 100:.2f}%",
            ]
        )

    report = diagnostic_report or {}
    if diagnostic_path is not None:
        lines.append(f"诊断文件: {diagnostic_path}")
        issue_count = int(len(report.get("issues") or []))
        lines.append(f"诊断问题数: {issue_count}")
        for line in list(report.get("feedback_lines") or [])[:3]:
            lines.append(f"诊断提示: {line}")
    return lines


def _dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out


def build_universe_summary_line(cfg) -> str:
    backtest_cfg = getattr(cfg, "backtest", None)
    prefixes = tuple(getattr(backtest_cfg, "universe_prefixes", ()) or ())
    labels = []
    for raw_prefix in prefixes:
        prefix = str(raw_prefix or "").strip()
        if not prefix:
            continue
        labels.append(_UNIVERSE_PREFIX_LABELS.get(prefix, f"{prefix}*"))
    scope = "、".join(_dedupe_preserve_order(labels)) if labels else "全市场"

    filters = []
    if bool(getattr(backtest_cfg, "exclude_bj", False)):
        filters.append("排除北交所")
    if bool(getattr(backtest_cfg, "exclude_st", False)):
        filters.append("排除ST")
    suffix = f"（{'、'.join(filters)}）" if filters else ""
    return f"回测范围: {scope}{suffix}"


def build_market_state_summary_line(result: RunResult, *, cfg=None) -> str | None:
    payload = result.payload
    df = payload.equity_curve if isinstance(payload, CurvePayload) else None
    if not isinstance(df, pd.DataFrame) or "trade_date" not in df.columns or "sum_net_value" not in df.columns:
        return None

    work = df.loc[:, ["trade_date", "sum_net_value"]].copy()
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
    work["sum_net_value"] = pd.to_numeric(work["sum_net_value"], errors="coerce")
    work = (
        work.dropna(subset=["trade_date", "sum_net_value"])
        .sort_values("trade_date", kind="mergesort")
        .drop_duplicates(subset=["trade_date"], keep="last")
        .reset_index(drop=True)
    )
    if len(work) < 3:
        return None
    payload_input = {
        "dates": work["trade_date"].dt.strftime("%Y-%m-%d").tolist(),
        "net_value": [round(float(value), 6) for value in work["sum_net_value"].tolist()],
    }
    benchmark_payload = build_benchmark_curves_from_net_value_payload(payload_input, cfg=cfg)
    if benchmark_payload:
        payload_input = {**payload_input, **benchmark_payload}
    payload = compute_market_state_from_net_value_payload(payload_input)
    return summarize_market_state_payload(payload) if isinstance(payload, dict) else None


def build_result_meta_payload(result: RunResult) -> dict[str, Any] | None:
    payload = result.payload
    if not isinstance(payload, CurvePayload) or payload.metrics is None:
        return None
    metrics = payload.metrics
    return {
        "final_net_value": float(metrics.final_net_value),
        "cum_return": float(metrics.final_net_value - 1),
        "max_drawdown": float(metrics.max_drawdown),
        "signal_stock_count": int(result.request.signal_stock_count),
        "actual_segment_trade_count": int(metrics.actual_segment_trade_count),
        "actual_segment_avg_trade_return": float(metrics.actual_segment_avg_trade_return),
        "actual_segment_win_rate": float(metrics.actual_segment_win_rate),
    }


class RunSummaryService:
    """Render final console summaries and attach result metadata."""

    def print_final_summary(
        self, ctx: RuntimeContext, result: object | None, *, ensure_meta: Callable[[], dict] | None = None
    ) -> None:
        if not isinstance(result, RunResult):
            raise TypeError("print_final_summary 需要 RunResult。")
        run_mode = result.request.mode

        ctx.warn_collector.emit_summary(ctx.raw_print)
        ctx.raw_print("\n" + "=" * 50)
        ctx.raw_print("回测结果汇总")
        ctx.raw_print(f"回测周期: {ctx.cfg.backtest.start_time} ~ {ctx.cfg.backtest.end_time}")
        ctx.raw_print(build_universe_summary_line(ctx.cfg))
        ctx.raw_print(f"当前耗时: {time.time() - ctx.start_ts:.2f} 秒")

        if run_mode == RunMode.ASSESS or run_mode == "assess":
            payload = result.payload
            self.print_assess_summary(ctx, payload.summary_df if isinstance(payload, AssessPayload) else None)
            return

        if not isinstance(result.payload, CurvePayload) or result.payload.metrics is None:
            return

        market_state_line = build_market_state_summary_line(result, cfg=ctx.cfg)
        if market_state_line:
            ctx.raw_print(market_state_line)

        diagnostic_path = getattr(ctx, "diagnostic_path", None)
        diagnostic_report = getattr(ctx, "diagnostic_report", None) or {}
        for line in build_curve_summary_lines(
            result=result, diagnostic_path=diagnostic_path, diagnostic_report=diagnostic_report
        ):
            ctx.raw_print(line)

        meta = ctx.meta or (ensure_meta() if ensure_meta is not None else {})
        result_payload = build_result_meta_payload(result)
        if result_payload is not None:
            meta["result"] = result_payload
            ctx.meta = meta

    def print_assess_summary(self, ctx: RuntimeContext, summary_df: pd.DataFrame | None) -> None:
        for line in build_assess_summary_lines(summary_df):
            ctx.raw_print(line)
