from __future__ import annotations

import argparse
import csv
import json
import pprint
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
GENERATED_OUTPUT_ROOT = ROOT / "strategy_library" / "generated"
DEFAULT_OUTPUT_DIR = ROOT / "strategy_library" / "generated" / "bulk_40000"
DEFAULT_COUNT = 40000
FAMILY_VARIANT_COUNT = 400
DEFAULT_REPLICAS_PER_VARIANT = 4
SUPPORT_TEMPLATE_DIR = ROOT / "strategy_library" / "generated" / "bulk_10000"
SUPPORT_TEMPLATE_FILES = (
    "_indicators.py",
    "_families_trend.py",
    "_families_reversal.py",
    "_families_expansion.py",
    "_families_price_volume.py",
    "support.py",
)
PORTFOLIO_OPTIONS = (
    (3, 1),
    (3, 2),
    (4, 2),
    (5, 2),
)
TIMING_OPTIONS = (
    {"enabled": False, "index_code": "000300.SH", "fast": 5, "slow": 20, "rule": "always_on"},
    {"enabled": True, "index_code": "000300.SH", "fast": 5, "slow": 20, "rule": "ma_cross"},
    {"enabled": True, "index_code": "000905.SH", "fast": 8, "slow": 34, "rule": "slope"},
    {"enabled": True, "index_code": "399006.SZ", "fast": 10, "slow": 40, "rule": "momentum"},
)


ParamFactory = Callable[[int, int], dict[str, Any]]


@dataclass(frozen=True)
class FamilySpec:
    slug: str
    title: str
    logic_tag: str
    regime_tag: str
    params_factory: ParamFactory


def _r(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def _style_tag(entry_level: int, exit_level: int) -> str:
    if entry_level <= 1 and exit_level <= 1:
        return "defensive"
    if entry_level >= 3 and exit_level >= 3:
        return "aggressive"
    if entry_level >= 3:
        return "tactical"
    if exit_level >= 3:
        return "durable"
    return "balanced"


def _replica_shift(replica_index: int) -> int:
    offsets = (0, 1, -1, 2, -2, 3, -3, 4)
    if replica_index < 0:
        raise ValueError("replica_index must be non-negative")
    return offsets[replica_index % len(offsets)]


def _adjust_numeric_param(key: str, value: Any, replica_index: int) -> Any:
    if replica_index == 0:
        return value

    shift = _replica_shift(replica_index)
    key_lower = str(key).lower()
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        step = 1
        if any(token in key_lower for token in ("slow", "window", "period", "lookback", "ema", "ma")):
            step = 2
        candidate = value + shift * step
        return max(1, candidate)
    if isinstance(value, float):
        scale = 1.0 + 0.03 * shift
        candidate = float(value) * scale
        if any(token in key_lower for token in ("min", "max", "entry", "exit", "floor", "ceiling", "band", "buffer", "loss", "profit")):
            candidate += 0.001 * shift
        if any(token in key_lower for token in ("volume_min", "atr_mult")):
            candidate += 0.01 * shift
        return _r(candidate)
    return value


def _apply_replica_variation(params: dict[str, Any], replica_index: int) -> dict[str, Any]:
    return {
        key: _adjust_numeric_param(key, value, replica_index)
        for key, value in params.items()
    }


def _ema_pullback_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "fast": 6 + entry_level * 2,
        "mid": 14 + entry_level * 3,
        "slow": 34 + entry_level * 6,
        "pullback_low": _r(0.010 + entry_level * 0.006),
        "pullback_high": _r(0.004 + entry_level * 0.002),
        "momentum_min": _r(0.015 + entry_level * 0.010),
        "volume_min": _r(0.90 + entry_level * 0.12, 2),
        "hold_days": 4 + exit_level,
        "stop_loss": _r(0.030 + exit_level * 0.008),
        "take_profit": _r(0.050 + exit_level * 0.015),
        "rebound_floor": _r(-0.020 + entry_level * 0.003),
    }


def _sma_cross_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "fast": 5 + entry_level * 2,
        "mid": 16 + entry_level * 3,
        "slow": 40 + entry_level * 8,
        "slope_lookback": 3 + exit_level,
        "slope_min": _r(0.002 + entry_level * 0.002),
        "hold_days": 5 + exit_level,
        "stop_loss": _r(0.025 + exit_level * 0.007),
        "take_profit": _r(0.045 + exit_level * 0.012),
    }


def _donchian_breakout_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "entry_window": 18 + entry_level * 4,
        "exit_window": 8 + exit_level * 2,
        "break_buffer": _r(entry_level * 0.0025),
        "volume_min": _r(0.95 + entry_level * 0.15, 2),
        "hold_days": 6 + exit_level,
        "stop_loss": _r(0.030 + exit_level * 0.008),
    }


def _adx_strength_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "adx_period": 12 + entry_level * 2,
        "adx_min": 18 + entry_level * 4,
        "di_gap": _r(0.04 + entry_level * 0.02),
        "ema_window": 18 + entry_level * 4,
        "hold_days": 5 + exit_level,
        "stop_loss": _r(0.028 + exit_level * 0.008),
    }


def _aroon_resume_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "aroon_window": 18 + entry_level * 4,
        "up_min": 58 + entry_level * 6,
        "down_max": 42 - min(entry_level, 3) * 4,
        "ema_window": 16 + entry_level * 3,
        "ret_min": _r(0.010 + entry_level * 0.010),
        "hold_days": 5 + exit_level,
    }


def _multi_ma_stack_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    base = 4 + entry_level
    return {
        "ma1": base + 2,
        "ma2": 10 + entry_level * 2,
        "ma3": 22 + entry_level * 4,
        "ma4": 48 + entry_level * 8,
        "pullback_band": _r(0.012 + entry_level * 0.003),
        "volume_min": _r(0.90 + entry_level * 0.10, 2),
        "hold_days": 5 + exit_level,
        "stop_loss": _r(0.028 + exit_level * 0.007),
    }


def _rsi_reclaim_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "rsi": 6 + entry_level * 2,
        "rsi_floor": 25 + entry_level * 3,
        "rsi_ceiling": 60 + exit_level * 4,
        "ema_window": 8 + entry_level * 2,
        "shadow_min": _r(0.22 + entry_level * 0.06),
        "hold_days": 3 + exit_level,
        "stop_loss": _r(0.025 + exit_level * 0.006),
    }


def _stochastic_reversal_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "k_window": 8 + entry_level * 2,
        "d_window": 3 + min(entry_level, 2),
        "entry_k": 18 + entry_level * 4,
        "exit_k": 62 + exit_level * 4,
        "hold_days": 3 + exit_level,
        "stop_loss": _r(0.024 + exit_level * 0.006),
    }


def _mfi_rebound_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "mfi_window": 8 + entry_level * 2,
        "mfi_entry": 22 + entry_level * 4,
        "mfi_exit": 60 + exit_level * 4,
        "ema_window": 10 + entry_level * 2,
        "shadow_min": _r(0.16 + entry_level * 0.05),
        "hold_days": 4 + exit_level,
    }


def _cci_reversal_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "cci_window": 12 + entry_level * 3,
        "cci_entry": -170 + entry_level * 18,
        "cci_exit": 80 + exit_level * 12,
        "ema_window": 10 + entry_level * 2,
        "hold_days": 4 + exit_level,
        "stop_loss": _r(0.026 + exit_level * 0.006),
    }


def _bollinger_revert_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "bb_window": 14 + entry_level * 3,
        "z_entry": _r(-2.30 + entry_level * 0.20),
        "z_exit": _r(-0.20 + exit_level * 0.15),
        "width_cap": _r(0.11 + entry_level * 0.02),
        "ema_window": 10 + entry_level * 2,
        "hold_days": 4 + exit_level,
    }


def _zscore_revert_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "mean_window": 12 + entry_level * 4,
        "z_entry": _r(-2.10 + entry_level * 0.18),
        "z_exit": _r(-0.15 + exit_level * 0.15),
        "ema_window": 8 + entry_level * 2,
        "hold_days": 4 + exit_level,
        "stop_loss": _r(0.024 + exit_level * 0.005),
    }


def _keltner_reclaim_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "kc_window": 12 + entry_level * 3,
        "atr_mult": _r(1.4 + entry_level * 0.2),
        "ema_window": 12 + entry_level * 3,
        "volume_min": _r(0.85 + entry_level * 0.12, 2),
        "hold_days": 4 + exit_level,
        "stop_loss": _r(0.026 + exit_level * 0.006),
    }


def _support_bounce_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "support_window": 18 + entry_level * 4,
        "support_band": _r(0.010 + entry_level * 0.004),
        "shadow_min": _r(0.22 + entry_level * 0.05),
        "volume_min": _r(0.90 + entry_level * 0.10, 2),
        "hold_days": 4 + exit_level,
        "stop_loss": _r(0.026 + exit_level * 0.006),
        "take_profit": _r(0.040 + exit_level * 0.012),
    }


def _atr_expansion_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "atr_window": 10 + entry_level * 3,
        "trend_window": 20 + entry_level * 5,
        "expansion_mult": _r(1.05 + entry_level * 0.10),
        "breakout_window": 16 + entry_level * 4,
        "volume_min": _r(0.95 + entry_level * 0.12, 2),
        "hold_days": 5 + exit_level,
        "stop_loss": _r(0.030 + exit_level * 0.008),
    }


def _squeeze_breakout_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "squeeze_window": 16 + entry_level * 4,
        "ema_window": 14 + entry_level * 3,
        "atr_mult": _r(1.3 + entry_level * 0.2),
        "volume_min": _r(0.95 + entry_level * 0.12, 2),
        "hold_days": 5 + exit_level,
        "stop_loss": _r(0.028 + exit_level * 0.008),
    }


def _inside_bar_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "breakout_buffer": _r(entry_level * 0.0015),
        "close_loc_min": _r(0.58 + entry_level * 0.06),
        "volume_min": _r(0.85 + entry_level * 0.12, 2),
        "ema_window": 12 + entry_level * 3,
        "hold_days": 3 + exit_level,
        "stop_loss": _r(0.024 + exit_level * 0.006),
    }


def _range_expansion_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "range_window": 12 + entry_level * 3,
        "range_ratio_min": _r(1.15 + entry_level * 0.12),
        "close_loc_min": _r(0.58 + entry_level * 0.05),
        "close_loc_exit": _r(0.40 - min(exit_level, 3) * 0.04),
        "momentum_min": _r(0.010 + entry_level * 0.010),
        "volume_min": _r(0.90 + entry_level * 0.10, 2),
        "hold_days": 4 + exit_level,
    }


def _volume_thrust_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "thrust_min": _r(0.015 + entry_level * 0.008),
        "volume_min": _r(1.05 + entry_level * 0.20, 2),
        "ema_window": 10 + entry_level * 2,
        "vol_exit": _r(0.65 + exit_level * 0.05, 2),
        "hold_days": 3 + exit_level,
        "stop_loss": _r(0.025 + exit_level * 0.006),
    }


def _obv_confirmation_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "obv_window": 10 + entry_level * 3,
        "breakout_window": 14 + entry_level * 4,
        "ema_window": 12 + entry_level * 3,
        "volume_min": _r(0.90 + entry_level * 0.12, 2),
        "hold_days": 5 + exit_level,
        "stop_loss": _r(0.028 + exit_level * 0.007),
    }


def _candle_strength_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "body_min": _r(0.45 + entry_level * 0.07),
        "body_exit": _r(0.28 + exit_level * 0.03),
        "close_loc_min": _r(0.60 + entry_level * 0.05),
        "ret_window": 8 + entry_level * 3,
        "ret_min": _r(0.010 + entry_level * 0.010),
        "volume_min": _r(0.90 + entry_level * 0.10, 2),
        "ema_window": 12 + entry_level * 2,
        "hold_days": 3 + exit_level,
    }


def _gap_followthrough_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "gap_min": _r(0.008 + entry_level * 0.004),
        "gap_max": _r(0.050 + entry_level * 0.010),
        "fill_allowance": _r(0.001 + exit_level * 0.001),
        "volume_min": _r(0.95 + entry_level * 0.15, 2),
        "ema_window": 12 + entry_level * 3,
        "hold_days": 2 + exit_level,
        "stop_loss": _r(0.024 + exit_level * 0.006),
    }


def _rolling_vwap_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "vwap_window": 10 + entry_level * 3,
        "volume_min": _r(0.90 + entry_level * 0.10, 2),
        "mom_window": 3 + min(entry_level, 3),
        "mom_min": _r(-0.010 + entry_level * 0.008),
        "hold_days": 4 + exit_level,
        "stop_loss": _r(0.024 + exit_level * 0.006),
    }


def _roc_acceleration_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "fast": 4 + entry_level,
        "slow": 12 + entry_level * 3,
        "accel_lookback": 2 + min(entry_level, 3),
        "roc_entry": _r(0.015 + entry_level * 0.010),
        "roc_slow_min": _r(0.010 + entry_level * 0.008),
        "roc_exit": _r(-0.010 - exit_level * 0.005),
        "ema_window": 12 + entry_level * 3,
        "hold_days": 4 + exit_level,
    }


def _macd_reaccel_params(entry_level: int, exit_level: int) -> dict[str, Any]:
    return {
        "fast": 8 + entry_level,
        "slow": 20 + entry_level * 3,
        "signal": 5 + min(entry_level, 4),
        "ema_window": 14 + entry_level * 3,
        "slow_ema": 34 + entry_level * 6,
        "hist_entry": _r(-0.002 + entry_level * 0.003),
        "hist_exit": _r(-0.010 - exit_level * 0.004),
        "hold_days": 5 + exit_level,
        "stop_loss": _r(0.026 + exit_level * 0.006),
    }


FAMILY_SPECS = (
    FamilySpec("ema_pullback_trend", "EMA Pullback Trend", "trend_following", "trend", _ema_pullback_params),
    FamilySpec("sma_cross_trend", "SMA Cross Trend", "trend_following", "trend", _sma_cross_params),
    FamilySpec("donchian_breakout", "Donchian Breakout", "breakout", "trend", _donchian_breakout_params),
    FamilySpec("adx_strength_breakout", "ADX Strength Breakout", "breakout", "trend", _adx_strength_params),
    FamilySpec("aroon_trend_resume", "Aroon Trend Resume", "trend_following", "trend", _aroon_resume_params),
    FamilySpec("multi_ma_stack", "Multi MA Stack", "trend_following", "trend", _multi_ma_stack_params),
    FamilySpec("rsi_reclaim_reversal", "RSI Reclaim Reversal", "reversal", "counter_trend", _rsi_reclaim_params),
    FamilySpec("stochastic_reversal", "Stochastic Reversal", "reversal", "counter_trend", _stochastic_reversal_params),
    FamilySpec("mfi_rebound", "MFI Rebound", "reversal", "counter_trend", _mfi_rebound_params),
    FamilySpec("cci_reversal", "CCI Reversal", "reversal", "counter_trend", _cci_reversal_params),
    FamilySpec("bollinger_mean_revert", "Bollinger Mean Revert", "mean_reversion", "range", _bollinger_revert_params),
    FamilySpec("zscore_mean_revert", "ZScore Mean Revert", "mean_reversion", "range", _zscore_revert_params),
    FamilySpec("keltner_reclaim", "Keltner Reclaim", "mean_reversion", "range", _keltner_reclaim_params),
    FamilySpec("support_bounce", "Support Bounce", "support_bounce", "range", _support_bounce_params),
    FamilySpec("atr_expansion_breakout", "ATR Expansion Breakout", "volatility_breakout", "expansion", _atr_expansion_params),
    FamilySpec("squeeze_breakout", "Squeeze Breakout", "volatility_breakout", "expansion", _squeeze_breakout_params),
    FamilySpec("inside_bar_breakout", "Inside Bar Breakout", "price_action_breakout", "expansion", _inside_bar_params),
    FamilySpec("range_expansion_follow", "Range Expansion Follow", "range_expansion", "expansion", _range_expansion_params),
    FamilySpec("volume_thrust", "Volume Thrust", "volume_confirmation", "volume", _volume_thrust_params),
    FamilySpec("obv_confirmation", "OBV Confirmation", "volume_confirmation", "volume", _obv_confirmation_params),
    FamilySpec("candle_strength_continuation", "Candle Strength Continuation", "candle_strength", "price_action", _candle_strength_params),
    FamilySpec("gap_followthrough", "Gap FollowThrough", "gap_continuation", "price_action", _gap_followthrough_params),
    FamilySpec("rolling_vwap_reclaim", "Rolling VWAP Reclaim", "vwap_reclaim", "price_volume", _rolling_vwap_params),
    FamilySpec("roc_acceleration", "ROC Acceleration", "momentum", "momentum", _roc_acceleration_params),
    FamilySpec("macd_reacceleration", "MACD ReAcceleration", "momentum", "momentum", _macd_reaccel_params),
)


def _total_capacity(replicas_per_variant: int) -> int:
    return len(FAMILY_SPECS) * FAMILY_VARIANT_COUNT * int(replicas_per_variant)


def _infer_package_name(output_dir: Path) -> str:
    resolved = output_dir.resolve()
    root = ROOT.resolve()
    try:
        rel = resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("output directory must stay inside the repository, or pass --package explicitly") from exc
    return ".".join(rel.parts)


def _validate_generated_output_dir(output_dir: Path) -> Path:
    resolved = output_dir.resolve()
    allowed_root = GENERATED_OUTPUT_ROOT.resolve()
    try:
        resolved.relative_to(allowed_root)
    except ValueError as exc:
        raise ValueError(f"output directory must be under {allowed_root}") from exc
    if resolved == allowed_root:
        raise ValueError(f"output directory must be a generated package below {allowed_root}, not the root itself")
    return resolved


def build_strategy_config(
    family: FamilySpec,
    ordinal: int,
    variant_index: int,
    replica_index: int,
    package_name: str,
    batch_name: str,
) -> dict[str, Any]:
    entry_level = variant_index % 5
    exit_level = (variant_index // 5) % 5
    timing_index = (variant_index // 25) % len(TIMING_OPTIONS)
    portfolio_index = (variant_index // 100) % len(PORTFOLIO_OPTIONS)
    timing = dict(TIMING_OPTIONS[timing_index])
    if bool(timing["enabled"]) and replica_index:
        shift = _replica_shift(replica_index)
        timing["fast"] = max(3, int(timing["fast"]) + shift)
        timing["slow"] = max(int(timing["fast"]) + 2, int(timing["slow"]) + shift * 2)
    portfolio_num_j, portfolio_num_i = PORTFOLIO_OPTIONS[portfolio_index]
    module_stem = f"bulk_{ordinal:05d}_{family.slug}"
    params = _apply_replica_variation(family.params_factory(entry_level, exit_level), replica_index)
    return {
        "generated_batch": batch_name,
        "generated_ordinal": ordinal,
        "generated_module": f"{package_name}.{module_stem}",
        "generated_family": family.slug,
        "generated_title": family.title,
        "generated_logic_tag": family.logic_tag,
        "generated_regime_tag": family.regime_tag,
        "generated_style_tag": _style_tag(entry_level, exit_level),
        "generated_variant_key": f"e{entry_level}_x{exit_level}_t{timing_index}_p{portfolio_index}",
        "generated_replica_index": replica_index,
        "generated_cluster_ordinal": 0,  # overwritten by generate_configs
        "portfolio_num_j": portfolio_num_j,
        "portfolio_num_i": portfolio_num_i,
        "use_index_timing": bool(timing["enabled"]),
        "timing": timing,
        "params": params,
    }


def generate_configs(count: int, package_name: str, batch_name: str, replicas_per_variant: int) -> list[dict[str, Any]]:
    if count < 1:
        raise ValueError("count must be positive")
    capacity = _total_capacity(replicas_per_variant)
    if count > capacity:
        raise ValueError(f"count={count} exceeds supported capacity={capacity}")
    configs: list[dict[str, Any]] = []
    ordinal = 1
    cluster_ordinal = 1
    for family in FAMILY_SPECS:
        for variant_index in range(FAMILY_VARIANT_COUNT):
            for replica_index in range(int(replicas_per_variant)):
                config = build_strategy_config(
                    family,
                    ordinal,
                    variant_index,
                    replica_index,
                    package_name,
                    batch_name,
                )
                config["generated_cluster_ordinal"] = cluster_ordinal
                configs.append(config)
                ordinal += 1
                if len(configs) >= count:
                    return configs
            cluster_ordinal += 1
    return configs


def _module_source(config: dict[str, Any]) -> str:
    config_literal = pprint.pformat(config, width=100, sort_dicts=False)
    ordinal = int(config["generated_ordinal"])
    slug = str(config["generated_family"])
    return (
        f'"""Auto-generated bulk strategy {ordinal}: {slug}."""\n\n'
        "from __future__ import annotations\n\n"
        "from .support import build_strategy\n\n"
        f"CONFIG = {config_literal}\n\n"
        "Strategy = build_strategy(CONFIG)\n"
    )


def _write_manifest_csv(path: Path, configs: list[dict[str, Any]]) -> None:
    fieldnames = [
        "ordinal",
        "module",
        "family",
        "title",
        "logic_tag",
        "regime_tag",
        "style_tag",
        "variant_key",
        "portfolio_num_j",
        "portfolio_num_i",
        "use_index_timing",
        "timing_rule",
        "timing_index_code",
        "timing_fast",
        "timing_slow",
        "replica_index",
        "cluster_ordinal",
        "params_json",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for config in configs:
            timing = dict(config["timing"])
            writer.writerow(
                {
                    "ordinal": int(config["generated_ordinal"]),
                    "module": str(config["generated_module"]),
                    "family": str(config["generated_family"]),
                    "title": str(config["generated_title"]),
                    "logic_tag": str(config["generated_logic_tag"]),
                    "regime_tag": str(config["generated_regime_tag"]),
                    "style_tag": str(config["generated_style_tag"]),
                    "variant_key": str(config["generated_variant_key"]),
                    "portfolio_num_j": int(config["portfolio_num_j"]),
                    "portfolio_num_i": int(config["portfolio_num_i"]),
                    "use_index_timing": int(bool(config["use_index_timing"])),
                    "timing_rule": str(timing.get("rule") or ""),
                    "timing_index_code": str(timing.get("index_code") or ""),
                    "timing_fast": int(timing.get("fast") or 0),
                    "timing_slow": int(timing.get("slow") or 0),
                    "replica_index": int(config.get("generated_replica_index", 0)),
                    "cluster_ordinal": int(config.get("generated_cluster_ordinal", 0)),
                    "params_json": json.dumps(config["params"], ensure_ascii=True, sort_keys=True, separators=(",", ":")),
                }
            )


def _write_manifest_json(path: Path, package_name: str, configs: list[dict[str, Any]]) -> None:
    family_counts: dict[str, int] = {}
    family_titles: dict[str, str] = {}
    family_logic: dict[str, str] = {}
    for config in configs:
        slug = str(config["generated_family"])
        family_counts[slug] = family_counts.get(slug, 0) + 1
        family_titles[slug] = str(config["generated_title"])
        family_logic[slug] = str(config["generated_logic_tag"])
    payload = {
        "package": package_name,
        "generated_count": len(configs),
        "family_count": len(family_counts),
        "replicas_per_variant": max(int(config.get("generated_replica_index", 0)) for config in configs) + 1 if configs else 0,
        "families": [
            {
                "slug": slug,
                "title": family_titles[slug],
                "logic_tag": family_logic[slug],
                "count": family_counts[slug],
            }
            for slug in sorted(family_counts, key=str.casefold)
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_package_scaffold(output_dir: Path, package_name: str, generated_count: int, replicas_per_variant: int) -> None:
    output_dir = _validate_generated_output_dir(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for pattern in ("bulk_*.py", "manifest.csv", "manifest.json", "__init__.py", "README.md", ".gitignore"):
        for path in sorted(output_dir.glob(pattern), key=lambda p: p.name.casefold()):
            if path.is_file():
                path.unlink()

    for filename in SUPPORT_TEMPLATE_FILES:
        src = SUPPORT_TEMPLATE_DIR / filename
        dst = output_dir / filename
        if src.resolve() == dst.resolve():
            continue
        shutil.copyfile(src, dst)

    (output_dir / "__init__.py").write_text(
        '"""Bulk-generated strategy modules."""\n\nfrom __future__ import annotations\n\n'
        f"GENERATED_COUNT = {generated_count}\n",
        encoding="utf-8",
    )
    (output_dir / ".gitignore").write_text("bulk_*.py\n", encoding="utf-8")
    (output_dir / "README.md").write_text(
        "# Bulk Strategies\n\n"
        f"Generated into `{package_name}`.\n\n"
        f"- Count: {generated_count}\n"
        f"- Replicas per variant cluster: {replicas_per_variant}\n"
        "- Shared runtime helpers: `support.py`\n"
        "- Full module list: `manifest.csv`\n"
        "- Summary metadata: `manifest.json`\n",
        encoding="utf-8",
    )


def write_package(output_dir: Path, package_name: str, configs: list[dict[str, Any]], *, manifest_only: bool = False) -> None:
    output_dir = _validate_generated_output_dir(output_dir)
    replicas_per_variant = max(int(config.get("generated_replica_index", 0)) for config in configs) + 1 if configs else 0
    _write_package_scaffold(output_dir, package_name, len(configs), replicas_per_variant)
    _write_manifest_csv(output_dir / "manifest.csv", configs)
    _write_manifest_json(output_dir / "manifest.json", package_name, configs)
    if manifest_only:
        return
    for config in configs:
        module_stem = str(config["generated_module"]).split(".")[-1]
        (output_dir / f"{module_stem}.py").write_text(_module_source(config), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate template-compatible bulk strategy modules.")
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT, help="number of strategies to generate")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="target package directory")
    parser.add_argument("--package", type=str, default="", help="optional import package name")
    parser.add_argument(
        "--replicas-per-variant",
        type=int,
        default=DEFAULT_REPLICAS_PER_VARIANT,
        help="number of raw replicas to generate for each logical base variant",
    )
    parser.add_argument("--manifest-only", action="store_true", help="write support files and manifest, but skip raw module wrappers")
    parser.add_argument("--dry-run", action="store_true", help="print a summary without writing files")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if int(args.replicas_per_variant) < 1:
        raise ValueError("replicas_per_variant must be positive")
    output_dir = args.output_dir
    if not output_dir.is_absolute():
        output_dir = ROOT / output_dir
    try:
        output_dir = _validate_generated_output_dir(output_dir)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    package_name = str(args.package).strip() or _infer_package_name(output_dir)
    batch_name = output_dir.name
    configs = generate_configs(
        int(args.count),
        package_name,
        batch_name,
        int(args.replicas_per_variant),
    )

    if args.dry_run:
        summary = {
            "package": package_name,
            "count": len(configs),
            "replicas_per_variant": int(args.replicas_per_variant),
            "capacity": _total_capacity(int(args.replicas_per_variant)),
            "manifest_only": bool(args.manifest_only),
            "first_module": configs[0]["generated_module"],
            "last_module": configs[-1]["generated_module"],
            "families": sorted({str(config["generated_family"]) for config in configs}),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    write_package(output_dir, package_name, configs, manifest_only=bool(args.manifest_only))
    print(f"generated_count={len(configs)}")
    print(f"package={package_name}")
    print(f"output_dir={output_dir}")
    print(f"manifest_only={int(bool(args.manifest_only))}")
    print(f"first_module={configs[0]['generated_module']}")
    print(f"last_module={configs[-1]['generated_module']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
