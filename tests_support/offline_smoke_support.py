from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "tests_support" / "fixtures" / "offline_smoke"
OFFLINE_SMOKE_STOCK_CODE = "300001.SZ"

from .env import temporary_env


@dataclass(frozen=True, slots=True)
class OfflineSmokeRun:
    result: object


def prepare_sample_data(sample_dir: Path) -> None:
    if not FIXTURE_ROOT.is_dir():
        raise FileNotFoundError(f"offline smoke fixture root missing: {FIXTURE_ROOT}")

    sample_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(FIXTURE_ROOT / "stock_basic.csv", sample_dir / "stock_basic.csv")
    shutil.copy2(FIXTURE_ROOT / "trade_calendar.csv", sample_dir / "trade_calendar.csv")
    shutil.copytree(FIXTURE_ROOT / "prices", sample_dir / "prices", dirs_exist_ok=True)


def _build_env_overrides(
    sample_dir: Path,
    *,
    profile_timing: bool = False,
    panel_source: str = "off",
    panel_path: Path | str | None = None,
) -> dict[str, str]:
    overrides = {
        "LOCAL_DATA_DIR": str(sample_dir.resolve()),
        "STRATEGY_MODULE": "strategy_library.builtin.offline_smoke",
        "FAST_PIPELINE": "1",
        "COMPUTE_METRICS": "1",
        "RUN_QUIET": "1",
        "PROFILE_TIMING": "1" if profile_timing else "0",
        "PLOT_NET_VALUE": "0",
        "CLEAR_OUTPUTS": "1",
        "CLEAR_ALL_TABLES": "0",
        "STATE_MACHINE_JIT": "0",
        "NET_VALUE_JIT": "0",
        "N_JOBS": "1",
        "PRICE_PANEL_SOURCE": str(panel_source or "off"),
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
    panel_source: str = "off",
    panel_path: Path | str | None = None,
):
    return temporary_env(
        _build_env_overrides(
            sample_dir,
            profile_timing=profile_timing,
            panel_source=panel_source,
            panel_path=panel_path,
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


def run_offline_smoke_backtest(
    *,
    profile_timing: bool = False,
    panel_source: str = "off",
    panel_path: Path | str | None = None,
) -> OfflineSmokeRun:
    sample_dir = _allocate_sample_dir()
    try:
        prepare_sample_data(sample_dir)
        with with_test_env(
            sample_dir,
            profile_timing=profile_timing,
            panel_source=panel_source,
            panel_path=panel_path,
        ):
            from backtest.portfolio_runner import run_portfolio_backtest_result
            from config import apply_config_overrides, get_config
            from core.execution_policy import get_execution_policy
            from runtime_lifecycle.reset import reset_runtime_state
            from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
            from strategies import load_strategy

            cfg = apply_config_overrides(
                get_config(),
                {"mysql.daily_fields": ()},
            )
            reset_runtime_state(clear_strategy_cache=True)
            strategy = load_strategy(cfg.strategy.module)
            spec = get_strategy_spec(module=strategy)
            execution_policy = get_execution_policy(cfg)
            risk_cfg = get_strategy_risk_config(module=strategy)
            result = run_portfolio_backtest_result(
                "20250102",
                "20250331",
                trade_func=strategy.trade_function,
                cfg=cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                stock_code_list=(OFFLINE_SMOKE_STOCK_CODE,),
                strategy=strategy,
            )
            return OfflineSmokeRun(result=result)
    finally:
        shutil.rmtree(sample_dir, ignore_errors=True)
