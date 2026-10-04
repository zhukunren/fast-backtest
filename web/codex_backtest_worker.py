"""Canonical authoring runner with parent-EOF process-tree cleanup."""

from __future__ import annotations

import queue
import threading

from web.codex_worker_input import read_commands


def validate_selected_stocks(codes: list[str]) -> None:
    """Keep explicit fixed/single symbols inside the Web stock admission policy."""
    if not codes:
        return
    from config import get_config
    from data import get_all_stocks

    catalog = get_all_stocks(cfg=get_config())
    names = catalog.set_index("stock_code")["stock_name"]
    rejected = [
        code
        for code in sorted(set(codes), key=str.casefold)
        if code.endswith(".BJ")
        or code not in names.index
        or not str(names.get(code, "")).strip()
        or "ST" in str(names.get(code, "")).upper()
    ]
    if rejected:
        raise ValueError(f"指定股票不存在或属于 ST/北交所，不能参与此任务：{rejected}")


def main() -> int:
    commands: queue.Queue = queue.Queue(maxsize=2)
    threading.Thread(target=read_commands, args=(commands,), daemon=True).start()
    command = commands.get()
    validate_selected_stocks(command.get("selected_stock_codes", []))
    args = command["args"]
    from tools.codex_strategy import main as run_canonical

    return run_canonical(args)


if __name__ == "__main__":
    raise SystemExit(main())
