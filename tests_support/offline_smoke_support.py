from __future__ import annotations

import os
import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "tests_support" / "fixtures" / "offline_smoke"
OFFLINE_SMOKE_STOCK_CODE = "300001.SZ"

from .env import temporary_env


@dataclass(frozen=True, slots=True)
class OfflineSmokeRun:
    result: object
    setup_elapsed_sec: float | None = None
    backtest_elapsed_sec: float | None = None
    price_cache_mode: str = "none"


def prepare_sample_data(sample_dir: Path) -> None:
    if not FIXTURE_ROOT.is_dir():
        raise FileNotFoundError(f"offline smoke fixture root missing: {FIXTURE_ROOT}")

    sample_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(FIXTURE_ROOT / "stock_basic.csv", sample_dir / "stock_basic.csv")
    shutil.copy2(FIXTURE_ROOT / "trade_calendar.csv", sample_dir / "trade_calendar.csv")
    shutil.copytree(FIXTURE_ROOT / "prices", sample_dir / "prices", dirs_exist_ok=True)


def build_sample_panel(sample_dir: Path, panel_path: Path) -> None:
    frames = []
    for csv_path in sorted((sample_dir / "prices").glob("*.csv"), key=lambda path: path.name.casefold()):
        frame = pd.read_csv(csv_path)
        if "stock_code" not in frame.columns:
            frame["stock_code"] = csv_path.stem
        frames.append(frame)
    if not frames:
        raise FileNotFoundError("offline smoke price fixture is empty")
    panel = pd.concat(frames, ignore_index=True)
    panel["trade_date"] = pd.to_datetime(
        panel["trade_date"].astype(str).str.strip(),
        format="%Y%m%d",
        errors="raise",
    ).dt.normalize()
    panel["stock_code"] = panel["stock_code"].astype(str).str.strip().str.upper()
    panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel_path.parent.mkdir(parents=True, exist_ok=True)
    panel.to_parquet(panel_path, index=False)
    manifest = {
        "rows": int(len(panel)),
        "stocks": int(panel["stock_code"].nunique()),
        "columns": list(panel.columns),
        "duplicate_keys": int(panel.duplicated(["stock_code", "trade_date"]).sum()),
        "min_trade_date": panel["trade_date"].min().strftime("%Y-%m-%d"),
        "max_trade_date": panel["trade_date"].max().strftime("%Y-%m-%d"),
    }
    (panel_path.with_suffix(".manifest.json")).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _build_env_overrides(
    sample_dir: Path,
    *,
    profile_timing: bool = False,
    panel_source: str = "parquet",
    panel_path: Path | str | None = None,
    output_root: Path | str | None = None,
) -> dict[str, str]:
    isolated_output_root = Path(output_root) if output_root is not None else sample_dir / "output"
    isolated_output_root = isolated_output_root.resolve()
    overrides = {
        "LOCAL_DATA_DIR": str(sample_dir.resolve()),
        "SIGNAL_DATA_DIR": str(isolated_output_root / "signal_data"),
        "STOCK_DATA_DIR": str(isolated_output_root / "stock_data"),
        "TRADE_DATA_DIR": str(isolated_output_root / "trade_data"),
        "RETURN_DATE_DIR": str(isolated_output_root / "return_date"),
        "RETURN_DATE_WITH_RETURNS_DIR": str(isolated_output_root / "return_date_with_returns"),
        "NET_VALUE_UNIQUE_DATE_DIR": str(isolated_output_root / "net_value_unique_date"),
        "STRATEGY_MODULE": "strategy_library.builtin.offline_smoke",
        "COMPUTE_METRICS": "1",
        "RUN_QUIET": "1",
        "PROFILE_TIMING": "1" if profile_timing else "0",
        "PLOT_NET_VALUE": "0",
        "CLEAR_OUTPUTS": "1",
        "CLEAR_ALL_TABLES": "0",
        "STATE_MACHINE_JIT": "0",
        "NET_VALUE_JIT": "0",
        "N_JOBS": "1",
        "PRICE_PANEL_SOURCE": str(panel_source or "parquet"),
        "OFFSET_DAYS": "0",
        "CHECK_TRADE_CALENDAR": "0",
        "PORTFOLIO_ENGINE": "legacy",
        "PYDANTIC_VALIDATE": "1",
        "PYDANTIC_VALIDATE_SAMPLE": "50",
    }
    if panel_path is not None:
        overrides["PRICE_PANEL_PATH"] = str(Path(panel_path).resolve())
    return overrides


def resolve_tmp_root() -> Path:
    override = str(os.environ.get("OFFLINE_SMOKE_TMP_ROOT") or "").strip()
    if override:
        try:
            tmp_root = Path(override)
            tmp_root.mkdir(parents=True, exist_ok=True)
            return tmp_root
        except Exception:
            pass

    candidates = (
        Path.home() / ".codex" / "memories" / "_pytest_tmp",
        Path(tempfile.gettempdir()) / "backtest_pytest_tmp",
        ROOT / "_pytest_tmp",
    )
    last_error: Exception | None = None
    for tmp_root in candidates:
        try:
            tmp_root.mkdir(parents=True, exist_ok=True)
            return tmp_root
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"unable to create offline smoke tmp root: {last_error}")


def with_test_env(
    sample_dir: Path,
    *,
    profile_timing: bool = False,
    panel_source: str = "parquet",
    panel_path: Path | str | None = None,
    output_root: Path | str | None = None,
):
    return temporary_env(
        _build_env_overrides(
            sample_dir,
            profile_timing=profile_timing,
            panel_source=panel_source,
            panel_path=panel_path,
            output_root=output_root,
        )
    )


def _allocate_sample_dir() -> Path:
    roots = []
    preferred_root = resolve_tmp_root()
    roots.append(preferred_root)
    fallback_root = Path.home() / ".codex" / "memories" / "_pytest_tmp"
    if fallback_root != preferred_root:
        roots.append(fallback_root)
    temp_root = Path(tempfile.gettempdir()) / "backtest_pytest_tmp"
    if temp_root not in roots:
        roots.append(temp_root)

    last_error: Exception | None = None
    for root in roots:
        try:
            root.mkdir(parents=True, exist_ok=True)
            sample_dir = root / f"offline_smoke_{uuid4().hex}"
            sample_dir.mkdir(parents=True, exist_ok=False)
            return sample_dir
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"unable to allocate offline smoke sample dir: {last_error}")


def _normalize_price_cache_mode(raw: object) -> str:
    value = str(raw or "none").strip().lower().replace("-", "_")
    if value in {"", "0", "false", "no", "none"}:
        return "none"
    raise ValueError("offline smoke only supports panel-backed price data")


def run_offline_smoke_backtest(
    *,
    profile_timing: bool = False,
    panel_source: str = "parquet",
    panel_path: Path | str | None = None,
    price_cache_mode: str = "none",
    artifact_policy: str = "none",
) -> OfflineSmokeRun:
    setup_started = perf_counter()
    normalized_price_cache_mode = _normalize_price_cache_mode(price_cache_mode)
    sample_dir = _allocate_sample_dir()
    try:
        prepare_sample_data(sample_dir)
        if str(panel_source or "parquet").strip().lower() != "parquet":
            raise ValueError("offline smoke only supports panel_source=parquet")
        generated_panel_path = sample_dir / "panel.parquet"
        build_sample_panel(sample_dir, generated_panel_path)
        effective_panel_path = Path(panel_path).resolve() if panel_path is not None else generated_panel_path
        with with_test_env(
            sample_dir,
            profile_timing=profile_timing,
            panel_source="parquet",
            panel_path=effective_panel_path,
        ):
            from backtest.orchestration import run_backtest
            from config import apply_config_overrides, get_config
            from core.execution_policy import get_execution_policy
            from core.market_timing import BoardMemberCache
            from runtime_lifecycle.reset import reset_runtime_state
            from strategies.api import load_strategy_descriptor

            cfg = apply_config_overrides(
                get_config(),
                {
                    "mysql.daily_fields": (),
                    "panel.source": "parquet",
                    "panel.path": str(effective_panel_path),
                },
            )
            reset_runtime_state(clear_strategy_cache=True)
            descriptor = load_strategy_descriptor(cfg.strategy.module)
            strategy = descriptor.strategy
            spec = descriptor.spec
            execution_policy = get_execution_policy(cfg)
            risk_cfg = descriptor.risk_control
            setup_elapsed_sec = perf_counter() - setup_started
            backtest_started = perf_counter()
            # The fixture does not exercise optional THS board capabilities.
            with patch(
                "data.timing_readers.create_board_member_cache",
                return_value=BoardMemberCache({}),
            ):
                result = run_backtest(
                    "20250102",
                    "20250331",
                    cfg=cfg,
                    spec=spec,
                    execution_policy=execution_policy,
                    risk_cfg=risk_cfg,
                    stock_code_list=(OFFLINE_SMOKE_STOCK_CODE,),
                    strategy_descriptor=descriptor,
                    strategy=strategy,
                    artifact_policy=artifact_policy,
                )
            return OfflineSmokeRun(
                result=result,
                setup_elapsed_sec=setup_elapsed_sec,
                backtest_elapsed_sec=perf_counter() - backtest_started,
                price_cache_mode=normalized_price_cache_mode,
            )
    finally:
        shutil.rmtree(sample_dir, ignore_errors=True)
