"""Minimal public daily backtest runner."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

from .broker import Broker
from .data import REQUIRED_PRICE_COLUMNS, _parse_trade_dates, load_prices
from .errors import StrategyError
from .result import BacktestResult
from .strategy import Strategy


@dataclass(slots=True)
class _Position:
    stock_code: str
    quantity: int
    avg_price: float
    last_close: float


class Backtest:
    """Run a simple daily long-only backtest from public inputs."""

    def __init__(self, *, strategy: Strategy, data: str | Path | pd.DataFrame, broker: Broker | None = None) -> None:
        self.strategy = strategy
        self.data = load_prices(data)
        self.broker = broker or Broker()

    def run(self) -> BacktestResult:
        signals = self._build_signals()
        cash = float(self.broker.cash)
        positions: dict[str, _Position] = {}
        trades: list[dict[str, Any]] = []
        equity_rows: list[dict[str, Any]] = []
        pending: pd.DataFrame | None = None

        dates = list(signals["trade_date"].drop_duplicates())
        for trade_date in dates:
            today = signals.loc[signals["trade_date"] == trade_date].copy()
            today_by_stock = today.set_index("stock_code", drop=False)
            if pending is not None:
                cash = self._execute_pending(
                    trade_date=trade_date,
                    pending=pending,
                    today_by_stock=today_by_stock,
                    cash=cash,
                    positions=positions,
                    trades=trades,
                )
            equity_rows.append(self._mark_to_market(trade_date, today_by_stock, cash, positions))
            pending = today

        equity_curve = pd.DataFrame(equity_rows)
        equity_curve["return"] = equity_curve["equity"] / float(self.broker.cash) - 1.0
        running_max = equity_curve["equity"].cummax()
        equity_curve["drawdown"] = equity_curve["equity"] / running_max - 1.0
        trades_frame = pd.DataFrame(
            trades,
            columns=["trade_date", "stock_code", "side", "price", "quantity", "value", "fee"],
        )
        positions_frame = pd.DataFrame(
            [
                {"stock_code": code, "quantity": pos.quantity, "avg_price": pos.avg_price}
                for code, pos in sorted(positions.items(), key=lambda item: item[0])
            ],
            columns=["stock_code", "quantity", "avg_price"],
        )
        metrics = {
            "total_return": float(equity_curve["return"].iloc[-1]) if not equity_curve.empty else 0.0,
            "max_drawdown": float(equity_curve["drawdown"].min()) if not equity_curve.empty else 0.0,
            "trades": float(len(trades_frame)),
        }
        return BacktestResult(
            equity_curve=equity_curve,
            trades=trades_frame,
            positions=positions_frame,
            metrics=metrics,
        )

    def _build_signals(self) -> pd.DataFrame:
        output = self.strategy.trade_function(self.data.copy())
        if not isinstance(output, pd.DataFrame):
            raise StrategyError("trade_function() must return a pandas DataFrame")
        if len(output) != len(self.data):
            raise StrategyError("trade_function() must preserve input row count")
        required = [*REQUIRED_PRICE_COLUMNS, self.strategy.buy_column, self.strategy.sell_column]
        missing = [column for column in required if column not in output.columns]
        if missing:
            raise StrategyError(f"strategy output missing required columns: {missing}")
        output = output.copy()
        output["trade_date"] = _parse_trade_dates(output["trade_date"])
        if output["trade_date"].isna().any():
            raise StrategyError("strategy output contains invalid trade_date values")
        if output["stock_code"].isna().any() or output["stock_code"].astype(str).str.strip().eq("").any():
            raise StrategyError("strategy output contains empty stock_code values")
        output["stock_code"] = output["stock_code"].astype(str).str.strip()
        self._check_preserved_price_rows(output)
        output[self.strategy.buy_column] = self._coerce_signal(output[self.strategy.buy_column], self.strategy.buy_column)
        output[self.strategy.sell_column] = self._coerce_signal(output[self.strategy.sell_column], self.strategy.sell_column)
        if self.strategy.score_column not in output.columns:
            output[self.strategy.score_column] = 0.0
        output[self.strategy.score_column] = pd.to_numeric(output[self.strategy.score_column], errors="coerce")
        output[self.strategy.score_column] = output[self.strategy.score_column].replace([np.inf, -np.inf], np.nan)
        output[self.strategy.score_column] = output[self.strategy.score_column].fillna(-1e12)
        return output.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)

    def _check_preserved_price_rows(self, output: pd.DataFrame) -> None:
        price_columns = list(REQUIRED_PRICE_COLUMNS)
        sort_columns = ["trade_date", "stock_code"]
        expected = self.data[price_columns].sort_values(sort_columns, kind="mergesort").reset_index(drop=True)
        actual = output[price_columns].sort_values(sort_columns, kind="mergesort").reset_index(drop=True)
        if not actual[sort_columns].equals(expected[sort_columns]):
            raise StrategyError("trade_function() must preserve input trade_date/stock_code rows")

        changed = []
        for column in price_columns[2:]:
            equal = actual[column].eq(expected[column]).fillna(False)
            if not bool(equal.all()):
                changed.append(column)
        if changed:
            raise StrategyError(f"trade_function() must preserve input OHLCV values: changed {changed}")

    @staticmethod
    def _coerce_signal(series: pd.Series, column: str) -> pd.Series:
        try:
            return pd.Series(
                [Backtest._coerce_signal_value(value, column) for value in series],
                index=series.index,
                dtype=bool,
            )
        except TypeError as exc:
            raise StrategyError(str(exc)) from exc

    @staticmethod
    def _coerce_signal_value(value: object, column: str) -> bool:
        if value is None or value is pd.NA or value is pd.NaT:
            return False
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if isinstance(value, (int, np.integer)) and value in (0, 1):
            return bool(value)
        if isinstance(value, (float, np.floating)):
            if np.isnan(value):
                return False
            if np.isfinite(value) and value in (0.0, 1.0):
                return bool(value)
        raise TypeError(f"strategy signal column {column!r} must contain boolean-compatible values")

    def _execute_pending(
        self,
        *,
        trade_date: pd.Timestamp,
        pending: pd.DataFrame,
        today_by_stock: pd.DataFrame,
        cash: float,
        positions: dict[str, _Position],
        trades: list[dict[str, Any]],
    ) -> float:
        cash = self._execute_sells(trade_date, pending, today_by_stock, cash, positions, trades)
        return self._execute_buys(trade_date, pending, today_by_stock, cash, positions, trades)

    def _execute_sells(
        self,
        trade_date: pd.Timestamp,
        pending: pd.DataFrame,
        today_by_stock: pd.DataFrame,
        cash: float,
        positions: dict[str, _Position],
        trades: list[dict[str, Any]],
    ) -> float:
        sell_rows = pending.loc[pending[self.strategy.sell_column]]
        for row in sell_rows.sort_values("stock_code", kind="mergesort").itertuples(index=False):
            stock_code = str(row.stock_code)
            position = positions.get(stock_code)
            if position is None or stock_code not in today_by_stock.index:
                continue
            open_price = self._frame_float(today_by_stock, stock_code, "open")
            price = self.broker.sell_price(open_price)
            proceeds, fee = self.broker.sell_proceeds(price, position.quantity)
            positions.pop(stock_code)
            cash += proceeds
            trades.append(self._trade_row(trade_date, stock_code, "sell", price, position.quantity, fee))
        return cash

    def _execute_buys(
        self,
        trade_date: pd.Timestamp,
        pending: pd.DataFrame,
        today_by_stock: pd.DataFrame,
        cash: float,
        positions: dict[str, _Position],
        trades: list[dict[str, Any]],
    ) -> float:
        buy_rows = pending.loc[pending[self.strategy.buy_column] & ~pending[self.strategy.sell_column]].copy()
        buy_rows = buy_rows.sort_values([self.strategy.score_column, "stock_code"], ascending=[False, True], kind="mergesort")
        for row in buy_rows.itertuples(index=False):
            stock_code = str(row.stock_code)
            if stock_code in positions or stock_code not in today_by_stock.index:
                continue
            slots_left = self.broker.max_positions - len(positions)
            if slots_left <= 0:
                break
            open_price = self._frame_float(today_by_stock, stock_code, "open")
            price = self.broker.buy_price(open_price)
            quantity = self.broker.round_buy_quantity(cash / slots_left, price)
            if quantity <= 0:
                continue
            total_cost, fee = self.broker.buy_cost(price, quantity)
            if total_cost > cash:
                continue
            cash -= total_cost
            positions[stock_code] = _Position(
                stock_code=stock_code,
                quantity=quantity,
                avg_price=price,
                last_close=price,
            )
            trades.append(self._trade_row(trade_date, stock_code, "buy", price, quantity, fee))
        return cash

    @staticmethod
    def _trade_row(
        trade_date: pd.Timestamp,
        stock_code: str,
        side: str,
        price: float,
        quantity: int,
        fee: float,
    ) -> dict[str, Any]:
        return {
            "trade_date": trade_date,
            "stock_code": stock_code,
            "side": side,
            "price": float(price),
            "quantity": int(quantity),
            "value": float(price) * int(quantity),
            "fee": float(fee),
        }

    @staticmethod
    def _mark_to_market(
        trade_date: pd.Timestamp,
        today_by_stock: pd.DataFrame,
        cash: float,
        positions: dict[str, _Position],
    ) -> dict[str, Any]:
        positions_value = 0.0
        for stock_code, position in positions.items():
            close_price = position.last_close
            if stock_code in today_by_stock.index:
                close_price = Backtest._frame_float(today_by_stock, stock_code, "close")
                position.last_close = close_price
            positions_value += close_price * position.quantity
        return {
            "trade_date": trade_date,
            "cash": float(cash),
            "positions_value": float(positions_value),
            "equity": float(cash + positions_value),
        }

    @staticmethod
    def _frame_float(frame: pd.DataFrame, index: str, column: str) -> float:
        return float(cast(Any, frame.at[index, column]))
