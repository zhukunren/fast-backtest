from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExecutionPolicy:
    buy_timing: str
    sell_timing: str
    shift_t1_sell: bool
    allow_intraday: bool

    def to_dict(self) -> dict:
        return {
            "buy_timing": self.buy_timing,
            "sell_timing": self.sell_timing,
            "shift_t1_sell": bool(self.shift_t1_sell),
            "allow_intraday": bool(self.allow_intraday),
        }


def _normalize_timing(value: str, *, field: str) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"next_open", "signal_close", "next_close", "signal_open"}:
        return raw
    if raw == "":
        raise ValueError(f"{field} 不能为空")
    raise ValueError(f"{field} 无法识别: {value!r}")


def get_execution_policy(cfg=None) -> ExecutionPolicy:
    if cfg is None:
        from config import get_config

        cfg = get_config()

    buy_timing = _normalize_timing(getattr(cfg.run, "exec_buy_timing", "next_open"), field="exec_buy_timing")
    sell_timing = _normalize_timing(getattr(cfg.run, "exec_sell_timing", "signal_close"), field="exec_sell_timing")
    shift_t1_sell = bool(getattr(cfg.run, "exec_shift_t1", True))
    allow_intraday = bool(getattr(cfg.run, "exec_allow_intraday", False))

    if buy_timing != "next_open":
        raise ValueError(f"exec_buy_timing 目前仅支持 next_open，收到: {buy_timing!r}")
    if sell_timing not in {"signal_close", "next_open"}:
        raise ValueError(f"exec_sell_timing 目前仅支持 signal_close/next_open，收到: {sell_timing!r}")
    if allow_intraday and sell_timing != "signal_close":
        raise ValueError("exec_allow_intraday=1 仅在 sell_timing=signal_close 时生效")

    return ExecutionPolicy(
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        shift_t1_sell=shift_t1_sell,
        allow_intraday=allow_intraday,
    )
