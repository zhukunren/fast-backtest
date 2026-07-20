"""Deterministic input preparation for V1 D4 release probes."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

try:
    from tools.v1_d4_protocol import frame_mapping_snapshot, frame_snapshot
except ModuleNotFoundError:
    from v1_d4_protocol import frame_mapping_snapshot, frame_snapshot  # type: ignore[no-redef]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _split_csv(raw: object) -> tuple[str, ...]:
    return tuple(item for item in (part.strip() for part in str(raw or "").split(",")) if item)


def _read_input_panel(args, *, cfg: object) -> pd.DataFrame:
    from data.market_panel import read_price_panel

    return read_price_panel(
        _split_csv(args.stock_codes),
        source="parquet",
        start_date=args.start_date,
        end_date=args.end_date,
        path=Path(args.panel_path),
        cfg=cfg,
    )


def prepare_fixed_local_prices(args, panel: pd.DataFrame) -> dict[str, pd.DataFrame]:
    prices_dir = Path(args.run_output_root).resolve() / "local_data" / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)
    required = ["trade_date", "stock_code", "open", "high", "low", "close", "volume"]
    missing = [column for column in required if column not in panel.columns]
    if missing:
        raise ValueError(f"fixed-rebalance input panel is missing columns: {missing}")
    frames: dict[str, pd.DataFrame] = {}
    for code in sorted(_split_csv(args.stock_codes), key=str.casefold):
        frame = panel.loc[panel["stock_code"].astype(str).str.upper().eq(code), required].copy()
        frame = frame.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        if frame.empty:
            raise ValueError(f"fixed-rebalance input panel has no rows for {code}")
        frame.to_csv(prices_dir / f"{code}.csv", index=False)
        frames[code] = frame
    return frames


def prepare_local_trade_calendar(args, panel: pd.DataFrame) -> dict[str, object]:
    if "trade_date" not in panel.columns:
        raise ValueError("D4 input panel is missing trade_date for the local calendar")
    calendar = pd.DataFrame(
        {"cal_date": pd.to_datetime(panel["trade_date"], errors="raise").dt.normalize()}
    )
    calendar = (
        calendar.drop_duplicates(subset=["cal_date"], keep="first")
        .sort_values("cal_date", kind="mergesort")
        .reset_index(drop=True)
    )
    if calendar.empty:
        raise ValueError("D4 input panel produced an empty local trade calendar")
    calendar["cal_date"] = calendar["cal_date"].dt.strftime("%Y%m%d")
    path = Path(args.run_output_root).resolve() / "local_data" / "trade_calendar.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    calendar.to_csv(path, index=False)
    return {
        "source": "panel_trade_dates",
        "frame": frame_snapshot(calendar),
        "file_sha256": _sha256_file(path),
    }


def input_snapshot(
    args,
    *,
    cfg: object,
) -> tuple[dict[str, object], dict[str, object]]:
    panel = _read_input_panel(args, cfg=cfg)
    trade_calendar_snapshot = prepare_local_trade_calendar(args, panel)
    if args.engine != "fixed_rebalance":
        return frame_snapshot(panel), trade_calendar_snapshot
    return (
        frame_mapping_snapshot(prepare_fixed_local_prices(args, panel)),
        trade_calendar_snapshot,
    )


__all__ = ["input_snapshot", "prepare_fixed_local_prices", "prepare_local_trade_calendar"]
