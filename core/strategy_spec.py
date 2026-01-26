"""
策略元信息解析与验证
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class StrategySpec:
    top_n: int
    sort_spec: tuple[tuple[str, bool], ...]  # (col, ascending), required
    use_index_timing: bool
    portfolio_num_j: int
    portfolio_num_i: int

    def to_dict(self) -> dict:
        return {
            "top_n": int(self.top_n),
            "sort_spec": [{"col": c, "ascending": bool(a)} for c, a in self.sort_spec],
            "use_index_timing": bool(self.use_index_timing),
            "portfolio_num_j": int(self.portfolio_num_j),
            "portfolio_num_i": int(self.portfolio_num_i),
        }


def _require_bool(value: Any, *, field: str) -> bool:
    if value is None:
        raise ValueError(f"{field} 不能为空（需要 bool 或可解析的字符串）")
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in {"1", "true", "yes", "y", "on"}:
        return True
    if s in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f"{field} 无法解析为 bool: {value!r} (支持 1/0, true/false, yes/no, on/off)")


def _require_int(value: Any, *, field: str, min_value: int = 1) -> int:
    if value is None:
        raise ValueError(f"{field} 不能为空（需要 int 或可解析的字符串）")
    try:
        v = int(str(value).strip())
    except Exception:
        raise ValueError(f"{field} 无法解析为 int: {value!r}") from None
    if v < min_value:
        raise ValueError(f"{field} 必须 >= {min_value}，实际为 {v}")
    return v


def parse_sort_spec(raw: Any) -> tuple[tuple[str, bool], ...]:
    """
    支持的格式：
    - "-a, b, +c"
    - ["-a", "b", "+c"]
    - [("a", False), ("b", True)]
    """
    if raw is None:
        raise ValueError("sort_spec 不能为空（需要至少一个排序字段）")

    tokens: list[Any]
    if isinstance(raw, str):
        tokens = [x.strip() for x in str(raw).split(",")]
    elif isinstance(raw, (list, tuple)):
        tokens = list(raw)
    else:
        raise ValueError(f"sort_spec 类型不支持: {type(raw).__name__} (支持 str/list/tuple)")

    out: list[tuple[str, bool]] = []
    seen: set[str] = set()

    def _add(col: Any, asc: Any) -> None:
        if col is None:
            return
        name = str(col).strip()
        if not name:
            return
        if name.lower() == "trade_date":
            return
        key = name.lower()
        if key in seen:
            return
        seen.add(key)
        out.append((name, bool(asc)))

    for tok in tokens:
        if tok is None:
            continue

        # tuple/list: (col, ascending)
        if isinstance(tok, (list, tuple)) and len(tok) == 2:
            _add(tok[0], _require_bool(tok[1], field="sort_spec[].ascending"))
            continue

        s = str(tok).strip()
        if not s:
            continue
        ascending = True
        if s.startswith("-"):
            ascending = False
            s = s[1:].strip()
        elif s.startswith("+"):
            s = s[1:].strip()
        if not s:
            continue
        _add(s, ascending)

    if not out:
        raise ValueError("sort_spec 不能为空（需要至少一个排序字段）")
    return tuple(out)


def _collect_strategy_meta(module: Any) -> dict[str, Any]:
    """从模块收集策略元信息"""
    meta: dict[str, Any] = {}
    for name in ("STRATEGY_META", "STRATEGY_SPEC", "STRATEGY_CONFIG"):
        v = getattr(module, name, None)
        if isinstance(v, dict):
            meta.update(v)

    # 兼容：模块级别的常量写法
    attr_map = {
        "TOP10_N": "top_n",
        "TOP_N": "top_n",
        "TOP10_SORT_SPEC": "sort_spec",
        "TOPN_SORT_SPEC": "sort_spec",
        "PORTFOLIO_NUM_J": "portfolio_num_j",
        "PORTFOLIO_NUM_I": "portfolio_num_i",
    }
    for attr, key in attr_map.items():
        if hasattr(module, attr):
            meta[key] = getattr(module, attr)

    return meta


# 缓存的策略模块引用
_strategy_module_cache: Optional[Any] = None


def set_strategy_module(module: Any) -> None:
    """设置当前使用的策略模块"""
    global _strategy_module_cache
    _strategy_module_cache = module
    _get_strategy_spec_cached.cache_clear()


@lru_cache(maxsize=1)
def _get_strategy_spec_cached() -> StrategySpec:
    global _strategy_module_cache

    if _strategy_module_cache is None:
        raise RuntimeError("策略未初始化：请先加载策略并调用 set_strategy_module(...)。")

    tf = _strategy_module_cache

    meta = _collect_strategy_meta(tf)
    if not meta:
        raise KeyError(
            "策略必须定义 `STRATEGY_META`（或 STRATEGY_SPEC/STRATEGY_CONFIG）字典，"
            "包含: sort_spec, portfolio_num_j, portfolio_num_i。"
        )

    missing = [
        k
        for k in ("sort_spec", "portfolio_num_j", "portfolio_num_i")
        if k not in meta
    ]
    if missing:
        raise KeyError(f"STRATEGY_META 缺少字段: {missing}")

    num_j = _require_int(meta.get("portfolio_num_j"), field="portfolio_num_j", min_value=1)
    num_i = _require_int(meta.get("portfolio_num_i"), field="portfolio_num_i", min_value=1)
    top_n = num_j * num_i
    raw_top_n = meta.get("top_n")
    if raw_top_n is not None:
        top_n_val = _require_int(raw_top_n, field="top_n", min_value=1)
        if top_n_val != top_n:
            raise ValueError(
                f"top_n 已由 portfolio_num_j*portfolio_num_i 推导，"
                f"无需显式配置（当前推导为 {top_n}，收到 {top_n_val}）"
            )
    sort_spec = parse_sort_spec(meta.get("sort_spec"))
    if "use_index_timing" in meta:
        use_index_timing = _require_bool(meta.get("use_index_timing"), field="use_index_timing")
    else:
        use_index_timing = False

    return StrategySpec(
        top_n=top_n,
        sort_spec=sort_spec,
        use_index_timing=use_index_timing,
        portfolio_num_j=num_j,
        portfolio_num_i=num_i,
    )


def get_strategy_spec(*, reload: bool = False) -> StrategySpec:
    if reload:
        _get_strategy_spec_cached.cache_clear()
    return _get_strategy_spec_cached()


def write_strategy_spec(path: str | Path, spec: StrategySpec) -> None:
    """
    将策略运行参数落盘到 JSON，便于复现。
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(spec.to_dict(), ensure_ascii=False, indent=2)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(str(tmp), str(p))


def get_strategy_module() -> Any:
    """
    返回当前策略模块（必须先调用 set_strategy_module）。
    """
    global _strategy_module_cache

    if _strategy_module_cache is None:
        raise RuntimeError("策略未初始化：请先加载策略并调用 set_strategy_module(...)。")
    return _strategy_module_cache


def resolve_trade_function(trade_func: Optional[Callable] = None) -> Callable:
    """
    返回可调用的 trade_function，优先使用传入的 trade_func。
    """
    if trade_func is not None:
        if not callable(trade_func):
            raise TypeError(f"trade_func 必须可调用，实际为: {type(trade_func).__name__}")
        return trade_func

    module = get_strategy_module()
    fn = getattr(module, "trade_function", None)
    if not callable(fn):
        raise AttributeError("策略模块缺少可调用的 trade_function。")
    return fn
