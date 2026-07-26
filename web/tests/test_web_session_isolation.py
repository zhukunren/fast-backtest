from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pandas as pd
import pytest

from app.runtime_bootstrap_service import RuntimeBootstrapService
from backtest.reporting.single_stock_outputs import write_single_stock_outputs
from backtest.reporting.stage_outputs import write_execution_outputs
from config import (
    apply_config_overrides,
    get_config,
    get_session_config,
    session_config_scope,
)
from core.caching.runtime_cache import create_runtime_cache
from tests_support.run_result_factory import vectorized_execution
from web import library_curves, run_config


_OUTPUT_PATHS = (
    "signal_data",
    "stock_data",
    "trade_data",
    "return_date",
    "return_date_with_returns",
    "net_value_unique_date",
)


def _output_cfg(base_cfg, root: Path, *, clear_outputs: bool = False):
    overrides = run_config.build_library_run_overrides(
        {"run.fast_pipeline": "0"},
        output_root=root,
    )
    overrides["run.clear_outputs"] = clear_outputs
    return apply_config_overrides(base_cfg, overrides)


def _write_fixed_outputs(cfg) -> tuple[Path, ...]:
    frame = pd.DataFrame({"trade_date": ["2024-01-02"], "value": [1.0]})
    single_paths = write_single_stock_outputs(
        cfg=cfg,
        stock_code="000001.SZ",
        signal_payload=frame,
        price_df=frame,
        trades_df=frame,
    )
    execution_paths = write_execution_outputs(
        cfg=cfg,
        execution=vectorized_execution(
            equity_curve=pd.DataFrame(
                {"trade_date": ["2024-01-02"], "sum_net_value": [1.0]}
            ),
            trading_frames={"position_1": frame},
            processed_frames={"position_1": frame},
        ),
    )
    return single_paths + tuple(source.path for source in execution_paths)


def test_timing_sessions_interleave_without_config_leakage(monkeypatch) -> None:
    process_cfg = get_config(reload=True)
    monkeypatch.setattr(library_curves, "get_config", lambda *, reload=False: process_cfg)
    barrier = Barrier(2)

    outer_cfgs = {
        "alpha": apply_config_overrides(
            process_cfg,
            {"backtest.start_time": "20300101", "backtest.end_time": "20300131"},
        ),
        "beta": apply_config_overrides(
            process_cfg,
            {"backtest.start_time": "20400101", "backtest.end_time": "20400131"},
        ),
    }
    date_indexes = {
        "alpha": pd.DatetimeIndex(["2024-01-02", "2024-01-03"]),
        "beta": pd.DatetimeIndex(["2025-02-03", "2025-02-04"]),
    }

    def _run(label: str) -> dict[str, object]:
        outer_cfg = outer_cfgs[label]
        seen: dict[str, object] = {}

        def _build_time_ok(_stock_code: str):
            active_cfg = get_session_config()
            seen["active"] = active_cfg
            barrier.wait(timeout=5)
            seen["after_interleave"] = get_session_config()
            return label

        with session_config_scope(outer_cfg):
            seen["before"] = get_session_config()
            seen["result"] = library_curves._call_build_time_ok_for_payload(
                _build_time_ok,
                date_indexes[label],
                {},
            )
            seen["after_call"] = get_session_config()
        seen["after_scope"] = get_session_config()
        return seen

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {label: executor.submit(_run, label) for label in sorted(outer_cfgs)}
        results = {label: future.result(timeout=10) for label, future in futures.items()}

    expected_end_dates = {"alpha": "20240103", "beta": "20250204"}
    for label, seen in results.items():
        active_cfg = seen["active"]
        assert seen["before"] is outer_cfgs[label]
        assert active_cfg is seen["after_interleave"]
        assert active_cfg is not outer_cfgs[label]
        assert active_cfg.backtest.end_time == expected_end_dates[label]
        assert seen["result"] == label
        assert seen["after_call"] is outer_cfgs[label]
        assert seen["after_scope"] is process_cfg

    assert results["alpha"]["active"] is not results["beta"]["active"]
    assert get_session_config() is process_cfg


def test_timing_session_restores_outer_config_after_callback_failure(monkeypatch) -> None:
    process_cfg = get_config(reload=True)
    outer_cfg = apply_config_overrides(
        process_cfg,
        {"backtest.start_time": "20300101", "backtest.end_time": "20300131"},
    )
    monkeypatch.setattr(library_curves, "get_config", lambda *, reload=False: process_cfg)

    def _fail(_stock_code: str):
        assert get_session_config() is not outer_cfg
        raise RuntimeError("timing callback failed")

    with session_config_scope(outer_cfg):
        with pytest.raises(RuntimeError, match="timing callback failed"):
            library_curves._call_build_time_ok_for_payload(
                _fail,
                pd.DatetimeIndex(["2024-01-02"]),
                {},
            )
        assert get_session_config() is outer_cfg

    assert get_session_config() is process_cfg


def test_web_output_overrides_claim_all_session_directories(tmp_path: Path) -> None:
    expected = {
        f"paths.{name}": tmp_path / name
        for name in _OUTPUT_PATHS
    }
    batch_overrides = run_config.build_batch_run_overrides(
        "strategy_library.builtin.demo",
        output_root=tmp_path,
        fast_pipeline=False,
    )
    library_overrides = run_config.build_library_run_overrides(
        {},
        output_root=tmp_path,
    )

    assert run_config.build_output_path_overrides(tmp_path) == expected
    assert expected.items() <= batch_overrides.items()
    assert expected.items() <= library_overrides.items()
    assert batch_overrides["run.fast_pipeline"] is False
    assert library_overrides["run.fast_pipeline"] is True


def test_clear_outputs_only_removes_fixed_files_owned_by_one_session(tmp_path: Path) -> None:
    process_cfg = get_config(reload=True)
    base_cfg = _output_cfg(process_cfg, tmp_path / "base")
    alpha_cfg = _output_cfg(base_cfg, tmp_path / "alpha", clear_outputs=True)
    beta_cfg = _output_cfg(base_cfg, tmp_path / "beta", clear_outputs=True)

    written = {
        "base": _write_fixed_outputs(base_cfg),
        "alpha": _write_fixed_outputs(alpha_cfg),
        "beta": _write_fixed_outputs(beta_cfg),
    }
    keep_path = Path(alpha_cfg.paths.signal_data) / "keep.json"
    keep_path.write_text("{}", encoding="utf-8")

    alpha_roots = {Path(getattr(alpha_cfg.paths, name)) for name in _OUTPUT_PATHS}
    assert all(path.parent in alpha_roots for path in written["alpha"])
    assert {path.name for path in written["alpha"]} >= {
        "000001.SZ_signal.csv",
        "000001.SZ_data.csv",
        "000001.SZ_trades.csv",
        "position_1.csv",
        "position_1_with_returns.csv",
        "merged_net_value_with_sum.csv",
    }

    RuntimeBootstrapService().clear_outputs_if_needed(
        SimpleNamespace(
            cfg=alpha_cfg,
            runtime_cache=create_runtime_cache(),
            raw_print=lambda *_args, **_kwargs: None,
        )
    )

    assert all(not path.exists() for path in written["alpha"])
    assert all(path.is_file() for path in written["base"])
    assert all(path.is_file() for path in written["beta"])
    assert keep_path.is_file()
