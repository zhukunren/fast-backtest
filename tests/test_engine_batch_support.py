from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.context import validate_panel_context
from backtest.engine_batch import run_backtest_all_stocks
from backtest.orchestration.signal_pipeline import validate_panel_signal_context
from core.exceptions import ConfigurationError, DataValidationError
from backtest.engine_batch_support import (
    _backtest_stock_code_list,
    _build_stock_industry_map_from_df,
    _load_stock_industry_map,
    _normalize_stock_industry_frame,
    _normalized_nonempty_stock_codes,
    _should_attach_industry_to_signals,
    build_backtest_universe_df,
    execute_panel_plan,
    resolve_backtest_universe,
)


pytestmark = pytest.mark.unit


def _make_cfg(
    *,
    exclude_bj: bool = False,
    exclude_st: bool = False,
    prefixes: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        backtest=SimpleNamespace(
            exclude_bj=exclude_bj,
            exclude_st=exclude_st,
            universe_prefixes=prefixes,
            benchmark_code="399006.SZ",
            benchmark_name="创业板指",
        ),
        portfolio=SimpleNamespace(
            enable_group_diversify=False,
            diversify_group_by="none",
        ),
    )


def test_build_stock_industry_map_normalizes_codes_and_keeps_first_match() -> None:
    universe_df = pd.DataFrame(
        {
            "stock_code": [" aaa.sz ", "", "AAA.SZ", "BBB.SZ", "ccc.sz"],
            "industry": ["计算机", "空白", "后续重复", "电子", "医药"],
        }
    )

    result = _build_stock_industry_map_from_df(
        universe_df,
        stock_code_list=["AAA.SZ", " ccc.sz ", None, ""],
    )

    assert result == {"AAA.SZ": "计算机", "CCC.SZ": "医药"}


def test_normalize_stock_industry_frame_keeps_required_columns() -> None:
    normalized = _normalize_stock_industry_frame(
        pd.DataFrame(
            {
                "stock_code": [" aaa.sz ", "", None],
                "industry": ["计算机", "空白", "电子"],
                "other": [1, 2, 3],
            }
        )
    )

    assert normalized is not None
    assert normalized.columns.tolist() == ["stock_code", "industry"]
    assert normalized["stock_code"].tolist() == ["AAA.SZ"]


def test_load_stock_industry_map_skips_source_for_empty_universe() -> None:
    with patch("backtest.engine_batch_support.get_all_stocks") as get_all_stocks_mock:
        result = _load_stock_industry_map(
            cfg=SimpleNamespace(),
            stock_code_list=[],
            universe_df=None,
        )

    assert result == {}
    get_all_stocks_mock.assert_not_called()


def test_normalized_nonempty_stock_codes_preserves_order() -> None:
    assert _normalized_nonempty_stock_codes(
        [" aaa.sz ", "", None, "BBB.SZ", "aaa.sz"]
    ) == ["AAA.SZ", "BBB.SZ", "AAA.SZ"]


@pytest.mark.parametrize(
    ("enabled", "group_by", "expected"),
    [
        (False, "industry", False),
        (True, "none", False),
        (True, "industry", True),
        (True, " INDUSTRY ", True),
    ],
)
def test_should_attach_industry_only_for_industry_diversification(
    enabled: bool,
    group_by: str,
    expected: bool,
) -> None:
    cfg = _make_cfg()
    cfg.portfolio.enable_group_diversify = enabled
    cfg.portfolio.diversify_group_by = group_by

    assert _should_attach_industry_to_signals(cfg) is expected


def test_build_backtest_universe_df_applies_filters_without_global_state() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "430001.BJ", "300001.SZ", "688001.SH"],
            "stock_name": ["*ST Alpha", "普通北交", "  st Beta", "成长股"],
        }
    )

    with patch(
        "backtest.engine_batch_support.get_all_stocks",
        return_value=all_stocks,
    ):
        result = build_backtest_universe_df(
            cfg=_make_cfg(exclude_bj=True, exclude_st=True, prefixes=("300", "688"))
        )

    assert result["stock_code"].tolist() == ["688001.SH"]


def test_build_backtest_universe_df_warns_without_stock_name() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "300001.SZ"],
            "industry": ["银行", "计算机"],
        }
    )

    with patch(
        "backtest.engine_batch_support.get_all_stocks",
        return_value=all_stocks,
    ), patch(
        "backtest.engine_batch_support.log_warn"
    ) as warn_mock:
        result = build_backtest_universe_df(cfg=_make_cfg(exclude_st=True))

    warn_mock.assert_called_once()
    assert result["stock_code"].tolist() == ["000001.SZ", "300001.SZ"]


def test_backtest_stock_code_list_coerces_values_in_order() -> None:
    universe_df = pd.DataFrame({"stock_code": ["000001.SZ", 300001, None]})

    assert _backtest_stock_code_list(universe_df) == ["000001.SZ", "300001", "None"]


def test_resolve_backtest_universe_uses_explicit_runtime_symbols() -> None:
    resolution = resolve_backtest_universe(
        cfg=_make_cfg(),
        stock_code_list=[" aaa.sz ", "", None, "BBB.SZ"],
        strategy_spec=None,
    )

    assert resolution.stock_code_list == ("AAA.SZ", "BBB.SZ")
    assert resolution.source == "runtime.stock_code_list"
    assert resolution.metadata == {"input_count": 4, "resolved_count": 2}


def _panel_context(*, dynamic=False):
    strategy = SimpleNamespace(compute_features=lambda panel: None)
    if not dynamic:
        strategy.compute_signals = lambda panel: None
    plan = SimpleNamespace(
        execution_mode="panel", uses_target_weights=dynamic,
        shared_plan=SimpleNamespace(
            execution_mode="panel", feature_plan=SimpleNamespace(execute=lambda panel: None),
        ),
    )
    return SimpleNamespace(
        strategy=strategy, strategy_descriptor=SimpleNamespace(strategy=strategy, plan=plan),
        strategy_plan=plan,
    )


@pytest.mark.parametrize("path,value,message", [
    ("strategy_descriptor", None, "loaded strategy descriptor"),
    ("strategy", None, "explicit strategy"),
    ("strategy_descriptor.strategy", object(), "same strategy"),
    ("strategy_descriptor.plan", None, "descriptor-owned strategy plan"),
    ("strategy_descriptor.plan.execution_mode", "single", "strategy plan execution_mode"),
    ("strategy_descriptor.plan.shared_plan", None, "descriptor-owned shared strategy plan"),
    ("strategy_descriptor.plan.shared_plan.execution_mode", "single", "shared strategy plan execution_mode"),
    ("strategy_plan", object(), "context.strategy_plan"),
    ("strategy_descriptor.plan.shared_plan.feature_plan", None, "compiled shared feature plan"),
    ("strategy.compute_features", None, "compute_features"),
    ("strategy.compute_signals", None, "compute_signals"),
    ("strategy_descriptor.plan.uses_target_weights", True, "decision kind"),
])
def test_panel_entrypoints_reject_invalid_context_before_loading_data(path, value, message):
    ctx = _panel_context()
    target = ctx
    *parents, field = path.split(".")
    for parent in parents:
        target = getattr(target, parent)
    setattr(target, field, value)
    with pytest.raises(DataValidationError, match=message):
        validate_panel_signal_context(ctx)
    with pytest.raises(ConfigurationError, match=message):
        run_backtest_all_stocks("20250102", "20250103", ctx=ctx)


def test_panel_entrypoints_reject_missing_context():
    with pytest.raises(DataValidationError, match="explicit context"):
        validate_panel_signal_context(None)
    with pytest.raises(ConfigurationError, match="explicit context"):
        run_backtest_all_stocks("20250102", "20250103", ctx=None)


@pytest.mark.parametrize("dynamic", [False, True])
def test_panel_context_preserves_signal_and_target_weight_hooks(dynamic):
    ctx = _panel_context(dynamic=dynamic)
    assert validate_panel_context(ctx, requires_signals=not dynamic) == (ctx.strategy_descriptor, ctx.strategy)
    with pytest.raises(DataValidationError, match="decision kind"):
        validate_panel_context(ctx, requires_signals=dynamic)
    ctx.strategy_plan.shared_plan.feature_plan = None
    ctx.strategy_plan.author_hook_compatibility = True
    assert validate_panel_context(ctx, requires_signals=not dynamic) == (ctx.strategy_descriptor, ctx.strategy)


@pytest.mark.parametrize("threads", [0, -2, None, "invalid"])
def test_panel_execution_rejects_invalid_worker_configuration(threads):
    with pytest.raises(ConfigurationError, match="kernel_threads"):
        execute_panel_plan(
            panel=None, panel_frame=None, descriptor=None, strategy=None, spec=None,
            cfg=SimpleNamespace(performance=SimpleNamespace(kernel_threads=threads)),
            profile_timing=False, timings={},
        )
