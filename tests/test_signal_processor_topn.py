import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest
from tests_support import temporary_env

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.signal.processor import _resolve_board_timing_runtime, _resolve_index_timing_mask, run_signal_pipeline
from core.exceptions import DataValidationError
from core.market_timing import create_index_timing_cache


pytestmark = pytest.mark.integration


class DummyStrategy:
    STRATEGY_META = {
        "sort_spec": [("score", False)],
        "portfolio_num_j": 1,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }


def _make_cfg() -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(
            topn_candidate_factor=1.0,
            quiet=False,
            precheck_tradable_topn=False,
            fast_pipeline=True,
            signal_read_fail_ratio=0.0,
        ),
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        tushare=SimpleNamespace(trade_cal_start="", trade_cal_end="", exchange=""),
        paths=SimpleNamespace(signal_data=Path("output/signal_data")),
        trade_constraints=SimpleNamespace(
            require_next_bar=True,
            enable_no_trade_day=False,
            enable_limit=False,
            limit_up_pct=0.1,
            limit_down_pct=0.1,
        ),
    )


def _make_spec(
    *,
    use_index_timing: bool = False,
    use_board_timing: bool = False,
    require_board_member: bool = False,
    board_index_codes: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        sort_spec=[("score", False)],
        top_n=1,
        use_index_timing=use_index_timing,
        use_board_timing=use_board_timing,
        require_board_member=require_board_member,
        board_index_codes=board_index_codes,
    )


def _single_signal_frames(*, extra_cols: dict[str, list[object]] | None = None) -> dict[str, pd.DataFrame]:
    payload = {
        "trade_date": ["2024-01-02"],
        "stock_code": ["AAA.SZ"],
        "direction": ["buy"],
        "score": [10.0],
    }
    if extra_cols:
        payload.update(extra_cols)
    return {"AAA.SZ": pd.DataFrame(payload)}


@contextmanager
def _with_test_env():
    with temporary_env({"FAST_PIPELINE": "1"}):
        yield


def main():
    strategy = DummyStrategy()
    signal_frames: dict[str, pd.DataFrame] = {}

    df_a = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "buy"],
            "score": [10.0, 1.0],
        }
    )
    df_b = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["BBB.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
            "score": [5.0, 2.0],
        }
    )
    df_c = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["CCC.SZ"],
            "direction": ["buy"],
            "score": [7.0],
        }
    )

    signal_frames["AAA.SZ"] = df_a
    signal_frames["BBB.SZ"] = df_b
    signal_frames["CCC.SZ"] = df_c

    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]

    with _with_test_env():
        with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
            from config import get_config
            from strategies.spec import get_strategy_spec

            cfg = get_config()
            spec = get_strategy_spec(module=strategy)
            result = run_signal_pipeline(
                        signal_frames=dict(signal_frames),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )

    df_topn = result.topn_df
    out_days = result.trade_days

    if out_days != trade_days:
        raise AssertionError(f"trade_days mismatch: {out_days} vs {trade_days}")
    if df_topn is None or df_topn.empty:
        raise AssertionError("df_topn should not be empty")

    day1 = df_topn.loc[df_topn["trade_date"] == pd.Timestamp("2024-01-02"), "stock_code"].tolist()
    day2 = df_topn.loc[df_topn["trade_date"] == pd.Timestamp("2024-01-03"), "stock_code"].tolist()
    if set(day1) != {"AAA.SZ", "CCC.SZ"}:
        raise AssertionError(f"day1 topn mismatch: {day1}")
    if set(day2) != {"AAA.SZ", "BBB.SZ"}:
        raise AssertionError(f"day2 topn mismatch: {day2}")

    stored = result.topn_df
    if stored is None or len(stored) != len(df_topn):
        raise AssertionError("merged_signals_df result length mismatch")

    print("[OK] signal_processor TopN")


def test_run_signal_pipeline_rejects_candidate_factor_below_one():
    strategy = DummyStrategy()
    signal_frames: dict[str, pd.DataFrame] = {}
    signal_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [10.0],
        }
    )
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = SimpleNamespace(
        run=SimpleNamespace(
            topn_candidate_factor=0.0,
            quiet=False,
            precheck_tradable_topn=False,
            fast_pipeline=True,
            signal_read_fail_ratio=0.0,
        ),
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        tushare=SimpleNamespace(trade_cal_start="", trade_cal_end="", exchange=""),
        paths=SimpleNamespace(signal_data=Path("output/signal_data")),
        trade_constraints=SimpleNamespace(require_next_bar=True),
    )

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        from strategies.spec import get_strategy_spec

        spec = get_strategy_spec(module=strategy)
        with pytest.raises(Exception, match=r"topn_candidate_factor=.*必须 >= 1.0"):
            run_signal_pipeline(
                        signal_frames=dict(signal_frames),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )


@pytest.mark.parametrize(
    "invalid_score",
    [True, "10.0", float("nan"), float("inf"), float("-inf")],
)
def test_run_signal_pipeline_rejects_invalid_topn_sort_values(
    invalid_score: object,
) -> None:
    trade_days = [pd.Timestamp("2024-01-02")]
    signal_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": ["2024-01-02"],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [invalid_score],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": ["2024-01-02"],
                "stock_code": ["BBB.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        ),
    }

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with pytest.raises(DataValidationError, match="TopN sort_spec invalid"):
            run_signal_pipeline(
                signal_frames=signal_frames,
                return_data=True,
                cfg=_make_cfg(),
                spec=_make_spec(),
            )


def test_run_signal_pipeline_skips_strategy_resolution_when_filters_do_not_need_it():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec()

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with patch(
            "backtest.signal.processor.resolve_strategy",
            side_effect=AssertionError("resolve_strategy should not be called"),
        ):
            result = run_signal_pipeline(
                signal_frames=_single_signal_frames(),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )

    assert result.topn_df is not None
    assert result.topn_df["stock_code"].tolist() == ["AAA.SZ"]


def test_resolve_index_timing_mask_reuses_precomputed_column_without_strategy_resolution():
    df_temp = pd.DataFrame({"time_ok": ["false"]})

    with patch(
        "backtest.signal.processor.resolve_strategy",
        side_effect=AssertionError("resolve_strategy should not be called"),
    ):
        timing_ok, strategy_obj = _resolve_index_timing_mask(
            df_temp,
            strategy="existing-strategy",
            trade_func=None,
            cfg=_make_cfg(),
        )

    assert timing_ok.tolist() == [False]
    assert strategy_obj == "existing-strategy"


def test_resolve_index_timing_mask_builds_time_ok_and_returns_resolved_strategy():
    df_temp = pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")]})
    resolve_calls: list[str] = []

    class _TimingStrategy:
        def build_time_ok(self, _code=None):
            return True

    with patch(
        "backtest.signal.processor.resolve_strategy",
        side_effect=lambda **kwargs: resolve_calls.append("resolve") or _TimingStrategy(),
    ):
        with patch(
            "core.market_timing.apply_timing_filter",
            side_effect=lambda payload, **kwargs: pd.Series(True, index=payload.index),
        ) as apply_mock:
            timing_ok, strategy_obj = _resolve_index_timing_mask(
                df_temp,
                strategy=None,
                trade_func=None,
                cfg=_make_cfg(),
                timing_cache=create_index_timing_cache(),
            )

    assert resolve_calls == ["resolve"]
    assert timing_ok.tolist() == [True]
    assert isinstance(strategy_obj, _TimingStrategy)
    assert apply_mock.call_count == 1


def test_resolve_board_timing_runtime_reuses_single_board_precomputed_flag_without_strategy_resolution():
    df_temp = pd.DataFrame({"board_time_ok": ["1"]})
    spec = _make_spec(use_board_timing=True, board_index_codes=("BK001",))

    with patch(
        "backtest.signal.processor.resolve_strategy",
        side_effect=AssertionError("resolve_strategy should not be called"),
    ):
        reuse_precomputed, strategy_obj, build_board_time_ok = _resolve_board_timing_runtime(
            df_temp,
            board_codes=["BK001"],
            spec=spec,
            strategy="existing-strategy",
            trade_func=None,
            cfg=_make_cfg(),
        )

    assert reuse_precomputed is True
    assert strategy_obj == "existing-strategy"
    assert build_board_time_ok is None


def test_resolve_board_timing_runtime_warns_and_falls_back_to_precomputed_for_multi_board_without_builder():
    df_temp = pd.DataFrame({"board_time_ok": [True]})
    spec = _make_spec(use_board_timing=True, board_index_codes=("BK001", "BK002"))
    resolve_calls: list[str] = []
    strategy_obj = SimpleNamespace()

    with patch(
        "backtest.signal.processor.resolve_strategy",
        side_effect=lambda **kwargs: resolve_calls.append("resolve") or strategy_obj,
    ):
        with pytest.raises(DataValidationError, match="build_board_time_ok"):
            _resolve_board_timing_runtime(
                df_temp,
                board_codes=["BK001", "BK002"],
                spec=spec,
                strategy=None,
                trade_func=None,
                cfg=_make_cfg(),
            )

    assert resolve_calls == ["resolve"]


def test_run_signal_pipeline_resolves_strategy_when_index_timing_needs_build_time_ok():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec(use_index_timing=True)
    resolve_calls: list[str] = []

    class _TimingStrategy:
        def build_time_ok(self, _code=None):
            return True

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with patch(
            "backtest.signal.processor.resolve_strategy",
            side_effect=lambda **kwargs: resolve_calls.append("resolve") or _TimingStrategy(),
        ):
            with patch(
                "core.market_timing.apply_timing_filter",
                side_effect=lambda df_temp, **kwargs: pd.Series(True, index=df_temp.index),
            ):
                result = run_signal_pipeline(
                    signal_frames=_single_signal_frames(),
                    return_data=True,
                    cfg=cfg,
                    spec=spec,
                )

    assert resolve_calls == ["resolve"]
    assert result.topn_df is not None
    assert result.topn_df["stock_code"].tolist() == ["AAA.SZ"]


def test_run_signal_pipeline_reuses_precomputed_board_time_ok_without_strategy_resolution():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec(
        use_board_timing=True,
        board_index_codes=("BK001",),
    )

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with patch(
            "backtest.signal.processor.resolve_strategy",
            side_effect=AssertionError("resolve_strategy should not be called"),
        ):
            result = run_signal_pipeline(
                signal_frames=_single_signal_frames(extra_cols={"board_time_ok": [True]}),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )

    assert result.topn_df is not None
    assert result.topn_df["stock_code"].tolist() == ["AAA.SZ"]


def test_run_signal_pipeline_parses_string_time_ok_without_strategy_resolution():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec(use_index_timing=True)

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with patch(
            "backtest.signal.processor.resolve_strategy",
            side_effect=AssertionError("resolve_strategy should not be called"),
        ):
            result = run_signal_pipeline(
                signal_frames=_single_signal_frames(extra_cols={"time_ok": ["false"]}),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )

    assert result.topn_df is not None
    assert result.topn_df.empty


def test_run_signal_pipeline_parses_string_board_time_ok_without_strategy_resolution():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec(
        use_board_timing=True,
        board_index_codes=("BK001",),
    )

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with patch(
            "backtest.signal.processor.resolve_strategy",
            side_effect=AssertionError("resolve_strategy should not be called"),
        ):
            result = run_signal_pipeline(
                signal_frames=_single_signal_frames(extra_cols={"board_time_ok": ["0"]}),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )

    assert result.topn_df is not None
    assert result.topn_df.empty


def test_run_signal_pipeline_rejects_all_board_mode_without_member_filter():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec(
        use_board_timing=True,
        require_board_member=False,
        board_index_codes=(),
    )

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with pytest.raises(ValueError, match="board_index_codes"):
            run_signal_pipeline(
                signal_frames=_single_signal_frames(),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )


def test_run_signal_pipeline_raises_when_all_board_filters_fail():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec(
        use_board_timing=True,
        require_board_member=True,
        board_index_codes=("BK001", "BK002"),
    )

    class _TimingStrategy:
        def build_board_time_ok(self, board_code: str):
            raise RuntimeError(f"boom:{board_code}")

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with patch(
            "backtest.signal.processor.resolve_strategy",
            return_value=_TimingStrategy(),
        ):
            with pytest.raises(DataValidationError, match="所有板块代码均无法生成有效的板块择时"):
                run_signal_pipeline(
                    signal_frames=_single_signal_frames(),
                    return_data=True,
                    cfg=cfg,
                    spec=spec,
                )


def test_run_signal_pipeline_keeps_running_when_some_boards_fail_but_some_succeed():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec(
        use_board_timing=True,
        require_board_member=True,
        board_index_codes=("BK001", "BK002"),
    )

    class _TimingStrategy:
        def build_board_time_ok(self, board_code: str):
            if board_code == "BK001":
                raise RuntimeError("boom")
            return pd.DataFrame(
                {
                    "trade_date": [pd.Timestamp("2024-01-02")],
                    "board_time_ok": [True],
                }
            )

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with patch(
            "backtest.signal.processor.resolve_strategy",
            return_value=_TimingStrategy(),
        ):
            with patch("backtest.signal.processor.get_board_members", return_value={"AAA.SZ"}):
                result = run_signal_pipeline(
                    signal_frames=_single_signal_frames(),
                    return_data=True,
                    cfg=cfg,
                    spec=spec,
                )

    assert result.topn_df is not None
    assert result.topn_df["stock_code"].tolist() == ["AAA.SZ"]


def test_run_signal_pipeline_rejects_invalid_precomputed_time_ok_value():
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = _make_cfg()
    spec = _make_spec(use_index_timing=True)

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        with patch(
            "backtest.signal.processor.resolve_strategy",
            side_effect=AssertionError("resolve_strategy should not be called"),
        ):
            with pytest.raises(DataValidationError, match="time_ok"):
                run_signal_pipeline(
                    signal_frames=_single_signal_frames(extra_cols={"time_ok": ["maybe"]}),
                    return_data=True,
                    cfg=cfg,
                    spec=spec,
                )


if __name__ == "__main__":
    main()
