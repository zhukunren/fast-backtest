from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = ROOT / "examples" / "sample_data"
PRICES = SAMPLE_DIR / "prices.csv"
UNIVERSE = SAMPLE_DIR / "universe.csv"
README = SAMPLE_DIR / "README.md"
REQUIRED_PRICE_COLUMNS = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")
REQUIRED_UNIVERSE_COLUMNS = ("stock_code", "name", "exchange", "sector")
MAX_SAMPLE_ROWS = 10_000


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit public sample data.")
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args(argv)

    failures = audit_sample_data()
    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        return 1
    if not args.quiet:
        print("[OK] sample data")
    return 0


def audit_sample_data() -> list[str]:
    failures: list[str] = []
    for path in (PRICES, UNIVERSE, README):
        if not path.is_file():
            failures.append(f"missing sample data file: {path.relative_to(ROOT)}")
    if failures:
        return failures

    prices = pd.read_csv(PRICES)
    universe = pd.read_csv(UNIVERSE)
    failures.extend(_check_prices(prices))
    failures.extend(_check_universe(prices, universe))
    failures.extend(_check_readme())
    return failures


def _check_prices(prices: pd.DataFrame) -> list[str]:
    failures: list[str] = []
    missing = [column for column in REQUIRED_PRICE_COLUMNS if column not in prices.columns]
    if missing:
        failures.append(f"prices.csv missing columns: {missing}")
        return failures
    if len(prices) > MAX_SAMPLE_ROWS:
        failures.append(f"prices.csv has too many rows: {len(prices)} > {MAX_SAMPLE_ROWS}")
    if prices[list(REQUIRED_PRICE_COLUMNS)].isna().any().any():
        failures.append("prices.csv contains null values")

    normalized = prices.copy()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="coerce")
    if normalized["trade_date"].isna().any():
        failures.append("prices.csv contains invalid trade_date values")
    normalized["stock_code"] = normalized["stock_code"].astype(str)
    for column in ("open", "high", "low", "close", "volume"):
        normalized[column] = pd.to_numeric(normalized[column], errors="coerce")
    if normalized[["open", "high", "low", "close", "volume"]].isna().any().any():
        failures.append("prices.csv contains non-numeric OHLCV values")

    expected = normalized.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)
    if not normalized[["trade_date", "stock_code"]].reset_index(drop=True).equals(expected[["trade_date", "stock_code"]]):
        failures.append("prices.csv must be sorted by trade_date and stock_code")
    if normalized.duplicated(["trade_date", "stock_code"]).any():
        failures.append("prices.csv contains duplicate trade_date/stock_code rows")
    if (normalized["volume"] < 0).any():
        failures.append("prices.csv contains negative volume")
    high_too_low = normalized["high"] < normalized[["open", "close", "low"]].max(axis=1)
    low_too_high = normalized["low"] > normalized[["open", "close", "high"]].min(axis=1)
    if (high_too_low | low_too_high).any():
        failures.append("prices.csv contains inconsistent OHLC values")
    return failures


def _check_universe(prices: pd.DataFrame, universe: pd.DataFrame) -> list[str]:
    failures: list[str] = []
    missing = [column for column in REQUIRED_UNIVERSE_COLUMNS if column not in universe.columns]
    if missing:
        failures.append(f"universe.csv missing columns: {missing}")
        return failures
    if universe[list(REQUIRED_UNIVERSE_COLUMNS)].isna().any().any():
        failures.append("universe.csv contains null values")
    if universe["stock_code"].duplicated().any():
        failures.append("universe.csv contains duplicate stock_code values")

    price_codes = set(prices["stock_code"].astype(str))
    universe_codes = set(universe["stock_code"].astype(str))
    if price_codes != universe_codes:
        failures.append(
            f"sample prices/universe stock_code mismatch: prices={sorted(price_codes)} "
            f"universe={sorted(universe_codes)}"
        )
    return failures


def _check_readme() -> list[str]:
    text = README.read_text(encoding="utf-8").casefold()
    failures: list[str] = []
    for token in ("synthetic", "not investment data", "prices.csv", "universe.csv"):
        if token not in text:
            failures.append(f"sample data README must mention {token!r}")
    return failures


if __name__ == "__main__":
    raise SystemExit(main())
