from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_batch_support import (
    MappingPriceFrameCacheAdapter,
    SlicePriceFrameCacheAdapter,
    _available_price_cache_codes,
    _backtest_stock_code_list,
    _build_batch_backend_policy,
    _build_batch_plan,
    _filter_stock_industry_frame_by_codes,
    _build_stock_industry_map_from_df,
    _format_missing_price_cache_coverage_message,
    _format_thread_backend_mysql_guard_message,
    _load_stock_industry_map,
    _mapping_price_cache_codes,
    _missing_price_cache_codes,
    _normalize_batch_backend_mode,
    _normalize_stock_industry_frame,
    _normalized_nonempty_stock_codes,
    _sort_stock_codes_for_batch_schedule,
    _registered_st_stock_codes,
    _requires_thread_backend,
    _resolve_parallel_backend,
    _signature_price_cache_codes,
    _thread_backend_coverage_message,
    _thread_backend_mysql_guard_message,
    adapt_batch_price_cache,
    build_backtest_universe_df,
)
from trading.market_rules import is_st_stock, register_st_codes


pytestmark = pytest.mark.unit


def _make_cfg(*, exclude_bj: bool = False, exclude_st: bool = False, prefixes: tuple[str, ...] = ()):
    return SimpleNamespace(
        backtest=SimpleNamespace(
            exclude_bj=exclude_bj,
            exclude_st=exclude_st,
            universe_prefixes=prefixes,
        )
    )


def test_build_stock_industry_map_normalizes_codes_filters_blanks_and_keeps_first_match() -> None:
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

    assert result == {
        "AAA.SZ": "计算机",
        "CCC.SZ": "医药",
    }


def test_normalize_stock_industry_frame_keeps_required_columns_and_drops_blank_codes() -> None:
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
    assert normalized["industry"].tolist() == ["计算机"]


def test_filter_stock_industry_frame_by_codes_normalizes_requested_codes_and_keeps_order() -> None:
    work_df = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ", "CCC.SZ"],
            "industry": ["计算机", "电子", "医药"],
        }
    )

    filtered = _filter_stock_industry_frame_by_codes(work_df, [" ccc.sz ", None, "", "AAA.SZ"])

    assert filtered["stock_code"].tolist() == ["AAA.SZ", "CCC.SZ"]
    assert filtered["industry"].tolist() == ["计算机", "医药"]


def test_load_stock_industry_map_skips_source_load_for_empty_stock_code_list() -> None:
    with patch("backtest.engine_batch_support.get_all_stocks") as get_all_stocks_mock:
        result = _load_stock_industry_map(
            cfg=SimpleNamespace(),
            stock_code_list=[],
            universe_df=None,
        )

    assert result == {}
    get_all_stocks_mock.assert_not_called()


def test_normalized_nonempty_stock_codes_preserves_order_and_filters_blanks() -> None:
    assert _normalized_nonempty_stock_codes([" aaa.sz ", "", None, "BBB.SZ", "aaa.sz"]) == [
        "AAA.SZ",
        "BBB.SZ",
        "AAA.SZ",
    ]


def test_build_backtest_universe_df_registers_st_codes_and_applies_filters() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "430001.BJ", "300001.SZ", "688001.SH"],
            "stock_name": ["*ST Alpha", "普通北交", "  st Beta", "成长股"],
        }
    )

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=all_stocks), patch(
        "backtest.engine_batch_support.register_st_codes"
    ) as register_mock:
        result = build_backtest_universe_df(
            cfg=_make_cfg(exclude_bj=True, exclude_st=True, prefixes=("300", "688"))
        )

    register_mock.assert_called_once_with({"000001.SZ", "300001.SZ"})
    assert result["stock_code"].tolist() == ["688001.SH"]
    assert result["stock_name"].tolist() == ["成长股"]


def test_registered_st_stock_codes_normalizes_and_filters_selected_codes() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": [" 000001.sz ", "", None, "300001.SZ", "000001.SZ"],
            "stock_name": ["*ST Alpha", "普通股", "ST Beta", "普通股", "ST Gamma"],
        }
    )
    st_mask = pd.Series([True, False, True, False, True], index=all_stocks.index)

    assert _registered_st_stock_codes(all_stocks, st_mask) == {"000001.SZ"}


def test_build_backtest_universe_df_reuses_st_mask_when_stock_name_exists() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "300001.SZ", "688001.SH"],
            "stock_name": ["*ST Alpha", "普通股", "ST Beta"],
        }
    )
    fake_st_mask = pd.Series([True, False, True], index=all_stocks.index)

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=all_stocks), patch(
        "backtest.engine_batch_support._st_stock_mask",
        return_value=fake_st_mask,
    ) as st_mask_mock, patch("backtest.engine_batch_support.register_st_codes"):
        result = build_backtest_universe_df(cfg=_make_cfg(exclude_st=True))

    st_mask_mock.assert_called_once()
    assert result["stock_code"].tolist() == ["300001.SZ"]


def test_build_backtest_universe_df_warns_and_skips_st_filter_without_stock_name() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "300001.SZ", "688001.SH"],
            "industry": ["银行", "计算机", "电子"],
        }
    )

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=all_stocks), patch(
        "backtest.engine_batch_support.register_st_codes"
    ) as register_mock, patch("backtest.engine_batch_support.log_warn") as warn_mock:
        result = build_backtest_universe_df(cfg=_make_cfg(exclude_st=True))

    register_mock.assert_called_once_with(set())
    warn_mock.assert_called_once()
    assert result["stock_code"].tolist() == ["000001.SZ", "300001.SZ", "688001.SH"]


def test_build_backtest_universe_df_without_names_clears_previous_st_snapshot() -> None:
    register_st_codes({"000001.SZ"})
    all_stocks = pd.DataFrame({"stock_code": ["000001.SZ", "300001.SZ"]})

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=all_stocks):
        build_backtest_universe_df(cfg=_make_cfg(exclude_st=False))

    assert is_st_stock("000001.SZ") is False


def test_build_backtest_universe_df_reuses_stock_code_string_series_across_filters() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "430001.BJ", "300001.SZ", "688001.SH"],
            "stock_name": ["普通股", "普通北交", "成长股", "科创股"],
        }
    )
    original_astype = pd.Series.astype
    stock_code_astype_calls = 0

    def _count_astype(self, *args, **kwargs):
        nonlocal stock_code_astype_calls
        dtype = args[0] if args else kwargs.get("dtype")
        if getattr(self, "name", None) == "stock_code" and dtype is str:
            stock_code_astype_calls += 1
        return original_astype(self, *args, **kwargs)

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=all_stocks), patch(
        "backtest.engine_batch_support.register_st_codes"
    ), patch.object(pd.Series, "astype", new=_count_astype):
        result = build_backtest_universe_df(
            cfg=_make_cfg(exclude_bj=True, prefixes=("300", "688"))
        )

    assert stock_code_astype_calls == 1
    assert result["stock_code"].tolist() == ["300001.SZ", "688001.SH"]


def test_build_backtest_universe_df_registers_st_codes_without_materializing_list() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "300001.SZ", "688001.SH"],
            "stock_name": ["*ST Alpha", "普通股", "ST Beta"],
        }
    )
    normalized_input = None
    original_normalizer = _normalized_nonempty_stock_codes

    def _capture(values):
        nonlocal normalized_input
        normalized_input = values
        return original_normalizer(values)

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=all_stocks), patch(
        "backtest.engine_batch_support._normalized_nonempty_stock_codes",
        side_effect=_capture,
    ), patch("backtest.engine_batch_support.register_st_codes") as register_mock:
        build_backtest_universe_df(cfg=_make_cfg())

    assert isinstance(normalized_input, pd.Series)
    assert normalized_input.tolist() == ["000001.SZ", "688001.SH"]
    register_mock.assert_called_once_with({"000001.SZ", "688001.SH"})


def test_backtest_stock_code_list_coerces_values_to_strings_in_order() -> None:
    universe_df = pd.DataFrame({"stock_code": ["000001.SZ", 300001, None]})

    assert _backtest_stock_code_list(universe_df) == ["000001.SZ", "300001", "None"]


def test_available_price_cache_codes_normalizes_mapping_and_signature_codes() -> None:
    class _FakeSignatureCache:
        def signature(self):
            return (("aaa.sz", "sig-a"), ("BBB.SZ", "sig-b"))

    mapping_codes = _available_price_cache_codes({" aaa.sz ": object(), "": object(), "bbb.sz": None})
    signature_codes = _available_price_cache_codes(_FakeSignatureCache())

    assert mapping_codes == {"AAA.SZ"}
    assert signature_codes == {"AAA.SZ", "BBB.SZ"}


def test_mapping_price_cache_codes_skips_none_values_and_handles_iteration_errors() -> None:
    class _BrokenMapping(dict):
        def items(self):
            raise RuntimeError("boom")

    assert _mapping_price_cache_codes({" aaa.sz ": object(), "bbb.sz": None}) == {"AAA.SZ"}
    assert _mapping_price_cache_codes(_BrokenMapping()) is None


def test_signature_price_cache_codes_rejects_malformed_entries() -> None:
    assert _signature_price_cache_codes((("aaa.sz", "sig-a"), ("BBB.SZ", "sig-b"))) == {
        "AAA.SZ",
        "BBB.SZ",
    }
    assert _signature_price_cache_codes(("AAA.SZ",)) is None


def test_adapt_batch_price_cache_wraps_mapping_with_slice_contract() -> None:
    adapter = adapt_batch_price_cache(
        {
            " aaa.sz ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
                    "close": [1.0, 2.0, 3.0],
                },
                index=[9, 8, 7],
            )
        }
    )

    assert isinstance(adapter, MappingPriceFrameCacheAdapter)
    assert adapter.requires_thread_backend is True
    assert adapter.worker_shared_proxy_enabled is False
    assert adapter.available_codes() == {"AAA.SZ"}
    out = adapter.slice_df("AAA.SZ", "20240102", "20240103")
    assert out is not None
    assert out["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert out["close"].tolist() == [2.0, 3.0]
    assert isinstance(out.index, pd.RangeIndex)


def test_mapping_price_cache_adapter_uses_full_window_fast_path() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
            "close": [1.0, 2.0, 3.0],
        },
        index=[9, 8, 7],
    )
    adapter = adapt_batch_price_cache(
        {"AAA.SZ": frame},
        start_date="20240101",
        end_date="20240103",
    )

    full = adapter.slice_df("AAA.SZ", "20240101", "20240103")
    partial = adapter.slice_df("AAA.SZ", "20240102", "20240103")

    assert full is not frame
    assert full["close"].tolist() == [1.0, 2.0, 3.0]
    assert isinstance(full.index, pd.RangeIndex)
    assert partial["close"].tolist() == [2.0, 3.0]


def test_adapt_batch_price_cache_wraps_slice_cache_and_preserves_signature_codes() -> None:
    class _FakeSliceCache:
        def __len__(self):
            return 1

        def signature(self):
            return (("aaa.sz", "sig-a"),)

        def slice_df(self, stock_code, start_date, end_date):
            return pd.DataFrame({"trade_date": pd.to_datetime([start_date]), "stock_code": [stock_code]})

    adapter = adapt_batch_price_cache(_FakeSliceCache())

    assert isinstance(adapter, SlicePriceFrameCacheAdapter)
    assert adapter.requires_thread_backend is False
    assert adapter.worker_shared_proxy_enabled is True
    assert len(adapter) == 1
    assert adapter.available_codes() == {"AAA.SZ"}
    assert adapter.signature() == (("aaa.sz", "sig-a"),)
    out = adapter.slice_df("AAA.SZ", "20240102", "20240103")
    assert out is not None
    assert out["stock_code"].tolist() == ["AAA.SZ"]


def test_thread_backend_guard_treats_stock_codes_case_insensitively() -> None:
    guard_msg = _thread_backend_mysql_guard_message(
        price_cache={"aaa.sz": object()},
        stock_code_list=["AAA.SZ"],
        n_jobs=2,
    )

    assert guard_msg is None


def test_missing_price_cache_codes_dedupes_and_sorts_missing_codes() -> None:
    assert _missing_price_cache_codes(
        ["AAA.SZ", "bbb.sz", "CCC.SZ", "BBB.SZ", "", None],
        {"AAA.SZ"},
    ) == ["BBB.SZ", "CCC.SZ"]


def test_thread_backend_coverage_message_reports_missing_cache_coverage_sample() -> None:
    coverage_msg = _thread_backend_coverage_message(
        price_cache={"aaa.sz": object()},
        stock_code_list=["AAA.SZ", "bbb.sz", "CCC.SZ", "BBB.SZ"],
    )

    assert coverage_msg == "price_cache 未覆盖全部股票（缺失 2 支，sample=BBB.SZ, CCC.SZ）"


def test_format_missing_price_cache_coverage_message_caps_sample_to_first_five_codes() -> None:
    assert _format_missing_price_cache_coverage_message([]) is None
    assert _format_missing_price_cache_coverage_message(
        ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ", "EEE.SZ", "FFF.SZ"]
    ) == "price_cache 未覆盖全部股票（缺失 6 支，sample=AAA.SZ, BBB.SZ, CCC.SZ, DDD.SZ, EEE.SZ）"


def test_format_thread_backend_mysql_guard_message_preserves_coverage_context() -> None:
    msg = _format_thread_backend_mysql_guard_message("price_cache 未覆盖全部股票（缺失 2 支，sample=AAA.SZ, BBB.SZ）")

    assert "backend=threading" in msg
    assert "缺失 2 支" in msg
    assert "pool_size=1, max_overflow=0" in msg
    assert msg.endswith("或将 n_jobs=1。")


def test_thread_backend_coverage_message_handles_missing_or_unprovable_cache() -> None:
    class _UnknownCache:
        pass

    assert _thread_backend_coverage_message(price_cache=None, stock_code_list=["AAA.SZ"]) == "未提供 price_cache"
    assert (
        _thread_backend_coverage_message(price_cache=_UnknownCache(), stock_code_list=["AAA.SZ"])
        == "无法证明 _UnknownCache 已覆盖全部股票"
    )


def test_requires_thread_backend_only_for_caches_without_slice_df() -> None:
    class _SliceableCache:
        def slice_df(self):
            return None

    class _ProxyCache:
        pass

    assert _requires_thread_backend(None) is False
    assert _requires_thread_backend(_SliceableCache()) is False
    assert _requires_thread_backend(_ProxyCache()) is True
    assert _requires_thread_backend(MappingPriceFrameCacheAdapter({"AAA.SZ": pd.DataFrame()})) is True


def test_resolve_parallel_backend_normalizes_invalid_name_to_loky() -> None:
    backend, guard_msg = _resolve_parallel_backend(
        " weird-backend ",
        price_cache=None,
        stock_code_list=["AAA.SZ"],
        n_jobs=2,
    )

    assert backend == "loky"
    assert guard_msg is None


def test_resolve_parallel_backend_downgrades_unsafe_threading_to_serial() -> None:
    backend, guard_msg = _resolve_parallel_backend(
        " THREADING ",
        price_cache=None,
        stock_code_list=["AAA.SZ"],
        n_jobs=2,
    )

    assert backend == "serial"
    assert guard_msg is not None
    assert "未提供 price_cache" in guard_msg


def test_normalize_batch_backend_mode_supports_four_modes_and_defaults_to_auto() -> None:
    assert _normalize_batch_backend_mode(None) == "auto"
    assert _normalize_batch_backend_mode("  SERIAL  ") == "serial"
    assert _normalize_batch_backend_mode("loky") == "loky"
    assert _normalize_batch_backend_mode("threading") == "threading"
    assert _normalize_batch_backend_mode("weird-backend") == "auto"


def test_build_batch_backend_policy_records_loky_fallback_guard_without_changing_primary() -> None:
    policy = _build_batch_backend_policy(
        "loky",
        n_jobs=2,
        price_cache=None,
        stock_code_list=["AAA.SZ"],
    )

    assert policy.requested_mode == "loky"
    assert policy.candidate_backend == "loky"
    assert policy.effective_backend == "loky"
    assert policy.backend == "loky"
    assert policy.reason == "requested_loky"
    assert policy.fallback_backends == ("loky",)
    assert policy.fallback_guard_message is not None
    assert "未提供 price_cache" in policy.fallback_guard_message


def test_loky_fallback_guard_reports_partial_price_cache_coverage() -> None:
    class _PartialSliceCache:
        def available_codes(self):
            return {"AAA.SZ"}

        def slice_df(self, stock_code, start_date, end_date):
            return pd.DataFrame()

    policy = _build_batch_backend_policy(
        "loky",
        n_jobs=4,
        price_cache=_PartialSliceCache(),
        stock_code_list=["AAA.SZ", "BBB.SZ"],
    )

    assert policy.effective_backend == "loky"
    assert policy.fallback_backends == ("loky",)
    assert policy.fallback_guard_message is not None
    assert "缺失 1 支" in policy.fallback_guard_message
    assert "BBB.SZ" in policy.fallback_guard_message


def test_build_batch_backend_policy_keeps_threading_fallback_when_cache_is_proven() -> None:
    policy = _build_batch_backend_policy(
        "auto",
        n_jobs=2,
        price_cache={"AAA.SZ": object()},
        stock_code_list=["AAA.SZ"],
    )

    assert policy.effective_backend == "threading"
    assert policy.fallback_backends == ("threading",)
    assert policy.guard_message is None


def test_build_batch_backend_policy_keeps_mapping_adapter_on_threading() -> None:
    adapter = adapt_batch_price_cache(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "close": [1.0],
                }
            )
        }
    )

    policy = _build_batch_backend_policy(
        "auto",
        n_jobs=2,
        price_cache=adapter,
        stock_code_list=["AAA.SZ"],
    )

    assert policy.effective_backend == "threading"
    assert policy.reason == "price_cache_requires_thread_backend"
    assert policy.guard_message is None


def test_build_batch_plan_normalizes_jobs_codes_and_batch_size() -> None:
    plan = _build_batch_plan(
        stock_code_list=["AAA.SZ", 300001],
        n_jobs=0,
        batch_size=17,
        backend_mode="loky",
        price_cache=None,
    )

    assert plan.stock_code_list == ("AAA.SZ", "300001")
    assert plan.n_jobs == 1
    assert plan.batch_size == 17
    assert plan.should_run_serial is True


def test_sort_stock_codes_for_batch_schedule_prioritizes_larger_cached_frames(monkeypatch) -> None:
    monkeypatch.delenv("BATCH_SCHEDULE_MODE", raising=False)
    cache = {
        "AAA.SZ": pd.DataFrame({"close": [1.0]}),
        "BBB.SZ": pd.DataFrame({"close": [1.0, 2.0, 3.0]}),
        "CCC.SZ": pd.DataFrame({"close": [1.0, 2.0]}),
    }

    ordered = _sort_stock_codes_for_batch_schedule(
        ["AAA.SZ", "CCC.SZ", "BBB.SZ"],
        price_cache=cache,
    )

    assert ordered == ("BBB.SZ", "CCC.SZ", "AAA.SZ")


def test_sort_stock_codes_for_batch_schedule_can_preserve_input_order(monkeypatch) -> None:
    monkeypatch.setenv("BATCH_SCHEDULE_MODE", "none")

    ordered = _sort_stock_codes_for_batch_schedule(
        ["BBB.SZ", "AAA.SZ"],
        price_cache={"AAA.SZ": pd.DataFrame({"close": [1.0, 2.0, 3.0]})},
    )

    assert ordered == ("BBB.SZ", "AAA.SZ")
