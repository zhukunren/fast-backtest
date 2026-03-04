"""
Shared utility helpers for web server routes/jobs.
"""
from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

import pandas as pd

from config import get_config

from .constraint_parser import Constraint
from .path_utils import sanitize_strategy_name


_BUILTIN_MODULE_RE = re.compile(r"^strategies\.builtin\.([A-Za-z0-9_]+)$")


def safe_user_id(user_id: str) -> str:
    raw = str(user_id or "").strip()
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", raw)
    return safe or "user"


def safe_strategy_name(name: str) -> str:
    return sanitize_strategy_name(name, default="ai_strategy")


def is_under(path: Path, root: Path) -> bool:
    try:
        path_res = path.resolve()
        root_res = root.resolve()
    except Exception:
        return False
    try:
        return path_res.is_relative_to(root_res)
    except AttributeError:
        path_norm = os.path.normcase(str(path_res))
        root_norm = os.path.normcase(str(root_res))
        return os.path.commonpath([path_norm, root_norm]) == root_norm


def get_user_output_root(user_id: str) -> Path:
    safe_user = safe_user_id(user_id)
    return Path("output") / "users" / safe_user


def resolve_existing_strategy_path(user_id: str, raw: str) -> Optional[Path]:
    s = str(raw or "").strip()
    if not s:
        return None
    module_match = _BUILTIN_MODULE_RE.match(s)
    if module_match:
        builtin_path = Path("strategies") / "builtin" / f"{module_match.group(1)}.py"
        return builtin_path.resolve() if builtin_path.exists() else None
    path = Path(s)
    if not path.is_absolute():
        path = get_user_output_root(user_id) / path
    if path.suffix == "":
        path = path.with_suffix(".py")
    try:
        path_res = path.resolve()
    except Exception:
        return None
    user_root = get_user_output_root(user_id).resolve()
    builtin_root = (Path("strategies") / "builtin").resolve()
    if not (is_under(path_res, user_root) or is_under(path_res, builtin_root)):
        return None
    return path_res if path_res.exists() else None


def build_user_output_env(user_id: str) -> dict[str, str]:
    base = get_user_output_root(user_id)
    return {
        "SIGNAL_DATA_DIR": str(base / "signal_data"),
        "STOCK_DATA_DIR": str(base / "stock_data"),
        "TRADE_DATA_DIR": str(base / "trade_data"),
        "RETURN_DATE_DIR": str(base / "return_date"),
        "RETURN_DATE_WITH_RETURNS_DIR": str(base / "return_date_with_returns"),
        "NET_VALUE_UNIQUE_DATE_DIR": str(base / "net_value_unique_date"),
        "AI_OUTPUT_DIR": str(base / "ai_runs"),
    }


@contextmanager
def with_user_output_env(user_id: str):
    env_map = build_user_output_env(user_id)
    old_env = {k: os.environ.get(k) for k in env_map.keys()}
    for k, v in env_map.items():
        os.environ[k] = v
    try:
        get_config(reload=True)
        yield
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


@contextmanager
def with_ai_stats_env():
    env_map = {
        "COMPUTE_METRICS": "1",
    }
    old_env = {k: os.environ.get(k) for k in env_map.keys()}
    for k, v in env_map.items():
        os.environ[k] = v
    try:
        get_config(reload=True)
        yield
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


def normalize_date(value: str) -> str:
    s = str(value or "").strip()
    if re.match(r"^\d{8}$", s):
        return s
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}{m.group(2)}{m.group(3)}"
    m = re.match(r"^(\d{4})/(\d{2})/(\d{2})", s)
    if m:
        return f"{m.group(1)}{m.group(2)}{m.group(3)}"
    digits = re.sub(r"\D", "", s)
    return digits[:8] if len(digits) >= 8 else s


def parse_int_with_default(value: object, *, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return int(default)


def clamp_int(value: int, *, min_value: int, max_value: int) -> int:
    return max(min_value, min(max_value, value))


def normalize_percent_target(value: object, *, allow_percent: bool) -> float:
    try:
        v = float(value)
    except Exception:
        return 0.0
    if allow_percent and abs(v) > 1:
        return v / 100.0
    return v


def goal_to_constraints(goal: str, target_value: object) -> list[Constraint]:
    g = str(goal or "").strip().upper()
    if not g:
        return []
    metric = ""
    op = ">="
    if g in {"MAX_SHARPE", "MAX_SHARPE_RATIO"}:
        metric = "sharpe_ratio"
    elif g in {"MAX_RETURN", "MAX_TOTAL_RETURN"}:
        metric = "cum_return"
    elif g in {"MIN_DRAWDOWN", "MIN_MAX_DRAWDOWN"}:
        metric = "max_drawdown"
        op = "<="
    elif g in {"HIGH_WIN_RATE", "MAX_WIN_RATE"}:
        metric = "win_rate"
    else:
        return []
    allow_percent = metric in {"cum_return", "max_drawdown", "win_rate"}
    value = float(normalize_percent_target(target_value, allow_percent=allow_percent))
    raw = f"{metric} {op} {value}"
    return [Constraint(metric=metric, op=op, value=value, raw=raw)]


def parse_json_from_text(text: str) -> Optional[dict]:
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("{") and raw.endswith("}"):
        try:
            return json.loads(raw)
        except Exception:
            pass
    match = re.search(r"\{.*\}", raw, re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return None
    return None


def compute_overview_from_summary(df: pd.DataFrame) -> dict:
    if df is None or df.empty:
        return {
            "stock_cnt": 0,
            "trade_cnt": 0,
            "win_rate": 0.0,
            "avg_trade_return": 0.0,
            "pos_trade_cnt": 0,
            "neg_trade_cnt": 0,
            "zero_trade_cnt": 0,
        }

    col_map = {
        "trade_cnt": ["交易笔数", "trade_count", "trade_cnt"],
        "win_rate": ["胜率", "win_rate"],
        "avg_trade_return": ["单笔平均收益率", "avg_return", "avg_trade_return"],
        "pos_trade_cnt": ["收益率为正的交易笔数", "pos_trade_cnt"],
        "neg_trade_cnt": ["收益率为负的交易笔数", "neg_trade_cnt"],
        "zero_trade_cnt": ["收益率为0的交易笔数", "zero_trade_cnt"],
    }

    def _pick_col(keys: list[str]) -> Optional[str]:
        for k in keys:
            if k in df.columns:
                return k
        return None

    trade_col = _pick_col(col_map["trade_cnt"])
    pos_col = _pick_col(col_map["pos_trade_cnt"])
    neg_col = _pick_col(col_map["neg_trade_cnt"])
    zero_col = _pick_col(col_map["zero_trade_cnt"])
    win_col = _pick_col(col_map["win_rate"])
    avg_col = _pick_col(col_map["avg_trade_return"])

    trade_cnt = int(pd.to_numeric(df[trade_col], errors="coerce").fillna(0).sum()) if trade_col else 0
    pos_cnt = int(pd.to_numeric(df[pos_col], errors="coerce").fillna(0).sum()) if pos_col else 0
    neg_cnt = int(pd.to_numeric(df[neg_col], errors="coerce").fillna(0).sum()) if neg_col else 0
    zero_cnt = int(pd.to_numeric(df[zero_col], errors="coerce").fillna(0).sum()) if zero_col else 0

    if trade_cnt > 0 and pos_cnt >= 0:
        win_rate = pos_cnt / trade_cnt
    elif win_col:
        win_rate = float(pd.to_numeric(df[win_col], errors="coerce").fillna(0).mean())
    else:
        win_rate = 0.0

    if avg_col:
        avg_trade_return = float(pd.to_numeric(df[avg_col], errors="coerce").fillna(0).mean())
    else:
        avg_trade_return = 0.0

    return {
        "stock_cnt": int(len(df)),
        "trade_cnt": trade_cnt,
        "win_rate": win_rate,
        "avg_trade_return": avg_trade_return,
        "pos_trade_cnt": pos_cnt,
        "neg_trade_cnt": neg_cnt,
        "zero_trade_cnt": zero_cnt,
    }


__all__ = [
    "build_user_output_env",
    "clamp_int",
    "compute_overview_from_summary",
    "get_user_output_root",
    "goal_to_constraints",
    "is_under",
    "normalize_date",
    "normalize_percent_target",
    "parse_int_with_default",
    "parse_json_from_text",
    "resolve_existing_strategy_path",
    "safe_strategy_name",
    "safe_user_id",
    "with_ai_stats_env",
    "with_user_output_env",
]
