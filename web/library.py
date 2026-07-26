"""
策略库管理器。

策略库位于 web 子系统本地的 strategy_library/ 下，每个子目录为一个策略：
  strategy_name/
    config.ini    — 策略模块 + 回测参数覆盖
    strategy.py   — 策略源码
    web_cache/artifact_generations/v1-schema-v2/
                  — immutable generation 回测缓存（current/manifest/READY + cache payloads）

对外接口:
  list_library()              → 全部策略条目（供运行器 / 内部逻辑使用）
  get_library_catalog()       → 策略库目录页数据（overview + filters + items）
  get_library_detail(name)    → 单策略详情
  get_library_net_value(name) → 净值曲线 + daily_holdings
  get_library_trades(name)    → 交易记录
  run_library_backtest(name)  → 运行回测并缓存
"""
from __future__ import annotations

import csv
import io
from datetime import datetime
from functools import wraps
from typing import Any

from config import get_config
from web.execution import execute_web_backtest
from web.exporter import (
    build_daily_holdings_payload,
    build_net_value_payload,
    build_position_changes_payload,
    build_positions_cache_payload,
    build_positions_payload,
    build_trades_payload,
)
from web.library_analysis import _coerce_finite_float
from web.progress_state import ProgressState
from web.run_config import build_library_run_overrides
from web.insights import health as _insights_health_module
from web.insights import holding_review as _insights_holding_review_module
from web.insights import metrics as _insights_metrics_module
from web.insights import strategy_analysis as _insights_strategy_analysis_module
from web import library_catalog as _library_catalog_module
from web import library_curves as _library_curves_module
from web import library_metadata as _library_metadata_module
from web import library_runtime as _library_runtime_module

_project_root = _library_metadata_module._project_root
_web_root = _library_metadata_module._web_root
LIBRARY_ROOT = _library_metadata_module.LIBRARY_ROOT
_WEB_BACKTEST_START = _library_metadata_module._WEB_BACKTEST_START
_WEB_BACKTEST_END = _library_metadata_module._WEB_BACKTEST_END
_FAMILY_SPECS = _library_metadata_module._FAMILY_SPECS
_LOCAL_FAMILY = _library_metadata_module._LOCAL_FAMILY
_FAMILY_FILTER_ORDER = _library_metadata_module._FAMILY_FILTER_ORDER
_STRATEGY_DISPLAY_OVERRIDES = _library_metadata_module._STRATEGY_DISPLAY_OVERRIDES
_STATUS_LABELS = _library_metadata_module._STATUS_LABELS
_BENCHMARK_NAME = _library_metadata_module._BENCHMARK_NAME
_BENCHMARK_DISPLAY_CODE = _library_metadata_module._BENCHMARK_DISPLAY_CODE
_BENCHMARK_SOURCE_CODES = _library_metadata_module._BENCHMARK_SOURCE_CODES

_PATCHABLE_DEPENDENCIES = (
    get_config,
    execute_web_backtest,
    build_daily_holdings_payload,
    build_net_value_payload,
    build_position_changes_payload,
    build_positions_cache_payload,
    build_positions_payload,
    build_trades_payload,
    build_library_run_overrides,
)

_FORWARD_MODULES = (
    _library_metadata_module,
    _library_catalog_module,
    _library_curves_module,
    _library_runtime_module,
    _insights_metrics_module,
    _insights_strategy_analysis_module,
    _insights_holding_review_module,
    _insights_health_module,
)

_progress_state = ProgressState(current_key="current", include_task_metadata=True)


def _empty_progress() -> dict[str, Any]:
    return _progress_state.empty()


def get_progress() -> dict[str, Any]:
    return _progress_state.snapshot(deep=True)


def is_running() -> bool:
    return _progress_state.is_running()


def reset_progress_state() -> dict[str, Any]:
    """Reset library backtest progress state and return the empty snapshot."""
    return _progress_state.reset(deep=True)


def cancel_progress_state(reason: str = "cancelled") -> dict[str, Any]:
    """Mark library backtest progress as cancelled and return a detached snapshot."""
    return _progress_state.cancel(reason=reason, deep=True)


_IMPLEMENTATIONS: dict[str, Any] = {}
_FORWARDERS: dict[str, Any] = {}


def _sync_forward_modules() -> None:
    root_globals = globals()
    for name, root_value in tuple(root_globals.items()):
        if name.startswith("__"):
            continue
        if name in _IMPLEMENTATIONS:
            forwarder = _FORWARDERS.get(name)
            value = _IMPLEMENTATIONS[name] if root_value is forwarder else root_value
        else:
            value = root_value
        for module in _FORWARD_MODULES:
            if name in vars(module):
                setattr(module, name, value)


def _make_forwarder(name: str, implementation: Any):
    @wraps(implementation)
    def _forward(*args, **kwargs):
        _sync_forward_modules()
        return implementation(*args, **kwargs)

    _forward.__name__ = name
    return _forward


for _module in _FORWARD_MODULES:
    for _name, _implementation in tuple(vars(_module).items()):
        if callable(_implementation) and getattr(_implementation, "__module__", None) == _module.__name__:
            _IMPLEMENTATIONS[_name] = _implementation

for _name, _implementation in _IMPLEMENTATIONS.items():
    _forwarder = _make_forwarder(_name, _implementation)
    _FORWARDERS[_name] = _forwarder
    globals()[_name] = _forwarder

get_library_catalog = _FORWARDERS["get_library_catalog"]
get_library_detail = _FORWARDERS["get_library_detail"]
get_library_health = _FORWARDERS["get_library_health"]
compute_derived_metrics = _FORWARDERS["compute_derived_metrics"]
compute_library_strategy_analysis = _FORWARDERS["compute_library_strategy_analysis"]

def build_library_export_payload() -> dict[str, Any]:
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "catalog": get_library_catalog(),
        "health": get_library_health(),
    }


def build_library_catalog_csv() -> str:
    columns = [
        "name",
        "title",
        "status",
        "status_label",
        "family",
        "module",
        "strategy_version",
        "version_status",
        "source_hash",
        "config_hash",
        "run_source_hash",
        "run_config_hash",
        "run_id",
        "start_time",
        "end_time",
        "cum_return",
        "max_drawdown",
        "win_rate",
        "trade_count",
        "rank",
        "cache_status",
        "cache_reason",
        "timestamp",
    ]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for item in get_library_catalog().get("items", []):
        if isinstance(item, dict):
            writer.writerow({key: item.get(key) for key in columns})
    return "\ufeff" + output.getvalue()


def _report_pct(value: Any, *, drawdown: bool = False) -> str:
    num = _coerce_finite_float(value)
    if num is None:
        return "-"
    sign = "-" if drawdown else ""
    return f"{sign}{abs(num) * 100:.2f}%" if drawdown else f"{num * 100:.2f}%"


def _report_number(value: Any, digits: int = 4) -> str:
    num = _coerce_finite_float(value)
    return "-" if num is None else f"{num:.{digits}f}"


def _find_catalog_entry(name: str) -> dict[str, Any] | None:
    catalog = get_library_catalog()
    for item in catalog.get("items", []):
        if isinstance(item, dict) and item.get("name") == name:
            return item
    return None


def build_strategy_markdown_report(name: str) -> str | None:
    entry = _find_catalog_entry(name)
    detail = get_library_detail(name)
    if entry is None and detail is None:
        return None

    entry = entry or {}
    result = detail.get("result", {}) if isinstance(detail, dict) else {}
    metrics = compute_derived_metrics(name) or {}
    analysis = compute_library_strategy_analysis(name)

    title = str(entry.get("title") or name)
    lines = [
        f"# {title}",
        "",
        f"- 策略名称：`{name}`",
        f"- 状态：{entry.get('status_label') or entry.get('status') or '-'}",
        f"- 模块：`{entry.get('module') or '-'}`",
        f"- 回测区间：{entry.get('start_time') or '-'} 至 {entry.get('end_time') or '-'}",
        f"- 生成时间：{datetime.now().isoformat(timespec='seconds')}",
        "",
        "## 绩效摘要",
        "",
        "| 指标 | 数值 |",
        "| --- | ---: |",
        f"| 累计收益 | {_report_pct(entry.get('cum_return') if entry.get('cum_return') is not None else result.get('cum_return'))} |",
        f"| 年化收益 | {_report_pct(metrics.get('ann_return'))} |",
        f"| 最大回撤 | {_report_pct(entry.get('max_drawdown') if entry.get('max_drawdown') is not None else result.get('max_drawdown'), drawdown=True)} |",
        f"| 夏普比率 | {_report_number(metrics.get('sharpe'))} |",
        f"| Calmar | {_report_number(metrics.get('calmar'))} |",
        f"| 胜率 | {_report_pct(entry.get('win_rate') if entry.get('win_rate') is not None else result.get('actual_segment_win_rate'))} |",
        f"| 交易笔数 | {entry.get('trade_count') if entry.get('trade_count') is not None else result.get('actual_segment_trade_count', '-')} |",
        "",
    ]

    if analysis:
        score = analysis.get("score", {})
        quality = analysis.get("sample_quality", {})
        return_profile = analysis.get("return_profile", {})
        diagnostics = analysis.get("diagnostics", [])
        lines.extend([
            "## 研究诊断",
            "",
            f"- 研究评分：{_report_number(score.get('value'), 1)} / 100（{score.get('grade') or '-'}）",
            f"- 样本区间：{quality.get('start_date') or '-'} 至 {quality.get('end_date') or '-'}，共 {quality.get('date_count') or 0} 个净值点",
            f"- 每日持仓覆盖率：{_report_pct(quality.get('holding_coverage'))}",
            f"- 正收益交易日占比：{_report_pct(return_profile.get('positive_day_ratio'))}",
            "",
        ])
        if diagnostics:
            lines.extend(["### 诊断标签", ""])
            for item in diagnostics:
                if isinstance(item, dict):
                    lines.append(f"- {item.get('label') or item.get('code')}: {item.get('detail') or ''}")
            lines.append("")
        yearly = analysis.get("period_stats", {}).get("yearly", []) if isinstance(analysis.get("period_stats"), dict) else []
        if yearly:
            lines.extend([
                "### 年度表现",
                "",
                "| 年度 | 收益 | 最大回撤 | 交易日 |",
                "| --- | ---: | ---: | ---: |",
            ])
            for item in yearly:
                if isinstance(item, dict):
                    lines.append(
                        f"| {item.get('period') or '-'} | "
                        f"{_report_pct(item.get('return'))} | "
                        f"{_report_pct(item.get('max_drawdown'), drawdown=True)} | "
                        f"{item.get('day_count') or 0} |"
                    )
            lines.append("")
    else:
        lines.extend([
            "## 研究诊断",
            "",
            "- 暂无有效净值缓存，无法生成研究诊断。",
            "",
        ])

    lines.extend([
        "## 缓存治理",
        "",
        f"- 缓存状态：{entry.get('cache_status') or '-'}",
        f"- 缓存原因：{entry.get('cache_reason') or '-'}",
        f"- 缓存区间：{entry.get('cache_actual_start_time') or '-'} 至 {entry.get('cache_actual_end_time') or '-'}",
    ])
    return "\n".join(lines).rstrip() + "\n"
