"""Bridge legacy ``trade_function(df)`` outputs into V2 signal intents."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, TYPE_CHECKING

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.enums import IntentSide
from engine_v2.domain.intents import SignalIntent

if TYPE_CHECKING:
    from engine_v2.api.models import RunSpec
    from engine_v2.data.bundle import MarketDataBundle


LegacyTradeFunction = Callable[[pd.DataFrame], pd.DataFrame]


class LegacyStrategyLike(Protocol):
    """Minimal legacy strategy shape used by the migration adapter."""

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame: ...


class LegacyFrameProvider(Protocol):
    """Resolve a per-symbol legacy price frame from the V2 market bundle."""

    def __call__(
        self,
        *,
        symbol: str,
        run_spec: "RunSpec",
        market_data: "MarketDataBundle",
    ) -> pd.DataFrame: ...


@dataclass(frozen=True, slots=True)
class LegacySignalAdapterColumns:
    """Explicit legacy column mapping consumed by the adapter."""

    trade_date: str = "trade_date"
    symbol: str = "stock_code"
    direction: str = "direction"
    score: str = "score"
    strength: str | None = "strength"
    buy_raw: str = "buy_signal_raw"
    sell_raw: str = "sell_signal_raw"
    buy: str = "buy_signal"
    sell: str = "sell_signal"
    time_ok: str | None = "time_ok"


def resolve_legacy_trade_function(strategy_like: LegacyStrategyLike | LegacyTradeFunction) -> LegacyTradeFunction:
    """Accept either a raw callable or a legacy strategy object."""
    if callable(strategy_like) and not hasattr(strategy_like, "trade_function"):
        return strategy_like

    trade_function = getattr(strategy_like, "trade_function", None)
    if callable(trade_function):
        return trade_function

    raise InvalidEngineRequestError(
        "Legacy signal adapter requires a callable or an object with trade_function(df)."
    )


def default_legacy_frame_provider(
    *,
    symbol: str,
    run_spec: "RunSpec",
    market_data: "MarketDataBundle",
) -> pd.DataFrame:
    """Load the symbol frame from ``MarketDataBundle.prices.frames``."""
    del run_spec

    frames = market_data.prices.frames
    if symbol not in frames:
        raise InvalidEngineRequestError(f"MarketDataBundle.prices.frames missing frame for symbol={symbol!r}.")

    frame = frames[symbol]
    if not isinstance(frame, pd.DataFrame):
        raise InvalidEngineRequestError(
            f"MarketDataBundle.prices.frames[{symbol!r}] must be a pandas.DataFrame."
        )
    return frame.copy()


def convert_legacy_trade_frame_to_intents(
    frame: pd.DataFrame,
    *,
    columns: LegacySignalAdapterColumns | None = None,
    default_score: float = 1.0,
    fallback_symbol: str | None = None,
) -> tuple[SignalIntent, ...]:
    """
    Convert a legacy trade frame into normalized V2 ``SignalIntent`` values.

    The conversion is deliberately narrow:
    - only ``direction`` is interpreted as trade intent
    - legacy raw/filtered flags stay in ``metadata``
    - no holding-state, slot-state, or rebalance semantics are inferred here
    """
    cols = columns or LegacySignalAdapterColumns()
    required = {cols.trade_date, cols.direction}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise InvalidEngineRequestError(f"Legacy trade_function output missing columns: {missing}")
    if cols.symbol not in frame.columns and not fallback_symbol:
        raise InvalidEngineRequestError(
            "Legacy trade_function output must provide stock_code, or the adapter must supply fallback_symbol."
        )

    if frame.empty:
        return ()

    normalized = frame.copy()
    normalized[cols.trade_date] = pd.to_datetime(normalized[cols.trade_date], errors="raise")
    sort_cols = [cols.trade_date]
    if cols.symbol in normalized.columns:
        sort_cols.append(cols.symbol)
    normalized = normalized.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)

    excluded = {cols.trade_date, cols.direction, cols.score}
    if cols.symbol in normalized.columns:
        excluded.add(cols.symbol)
    if cols.strength is not None:
        excluded.add(cols.strength)

    intents: list[SignalIntent] = []
    for row in normalized.to_dict(orient="records"):
        direction = _normalize_direction(row.get(cols.direction))
        if not direction:
            continue

        symbol = _resolve_symbol(row.get(cols.symbol, fallback_symbol), field_name=cols.symbol)
        trade_date = _normalize_trade_date(row.get(cols.trade_date))
        score = _coerce_required_float(row.get(cols.score, default_score), field_name=cols.score)
        strength = _coerce_optional_float(
            row.get(cols.strength) if cols.strength is not None else None,
            field_name=cols.strength or "strength",
        )

        metadata = {key: value for key, value in row.items() if key not in excluded}
        metadata["legacy_direction"] = direction

        intents.append(
            SignalIntent(
                trade_date=trade_date,
                symbol=symbol,
                side=_intent_side_from_direction(direction),
                score=score,
                strength=strength,
                metadata=metadata,
            )
        )
    return tuple(intents)


@dataclass(slots=True)
class LegacySignalAdapter:
    """
    Minimal migration adapter from legacy ``trade_function(df)`` to V2 intents.

    This adapter is intentionally not the end-state V2 strategy protocol. It only
    preserves the existing signal-generation surface so later phases can replace
    portfolio/execution/accounting independently.
    """

    legacy_strategy: LegacyStrategyLike | LegacyTradeFunction
    frame_provider: LegacyFrameProvider = default_legacy_frame_provider
    columns: LegacySignalAdapterColumns = field(default_factory=LegacySignalAdapterColumns)
    default_score: float = 1.0
    apply_time_ok: bool | None = None
    shift_t1_sell: bool = False
    allow_terminal_buy: bool | None = None
    trade_function: LegacyTradeFunction = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.trade_function = resolve_legacy_trade_function(self.legacy_strategy)

    def generate_intents(
        self,
        *,
        run_spec: "RunSpec",
        market_data: "MarketDataBundle",
    ) -> tuple[SignalIntent, ...]:
        ordered: list[tuple[str, str, int, SignalIntent]] = []
        next_index = 0

        for symbol in sorted(run_spec.universe, key=str.casefold):
            frame = self.frame_provider(symbol=symbol, run_spec=run_spec, market_data=market_data)
            if not isinstance(frame, pd.DataFrame):
                raise InvalidEngineRequestError(f"frame_provider for symbol={symbol!r} must return DataFrame.")

            prepared = self._prepare_input_frame(frame=frame, symbol=symbol, run_spec=run_spec)
            if prepared.empty:
                continue

            output = self.trade_function(prepared.copy())
            if not isinstance(output, pd.DataFrame):
                raise InvalidEngineRequestError("legacy trade_function must return pandas.DataFrame.")
            output = self._prepare_output_frame_for_intents(
                output=output,
                symbol=symbol,
                run_spec=run_spec,
                market_data=market_data,
            )

            for intent in convert_legacy_trade_frame_to_intents(
                output,
                columns=self.columns,
                default_score=self.default_score,
                fallback_symbol=symbol,
            ):
                if not self._intent_in_run_window(intent=intent, run_spec=run_spec):
                    continue
                ordered.append((intent.trade_date, intent.symbol, next_index, intent))
                next_index += 1

        ordered.sort(key=lambda item: (item[0], item[1], item[2]))
        return tuple(item[3] for item in ordered)

    def _prepare_input_frame(
        self,
        *,
        frame: pd.DataFrame,
        symbol: str,
        run_spec: "RunSpec",
    ) -> pd.DataFrame:
        trade_date_col = self.columns.trade_date
        symbol_col = self.columns.symbol

        if trade_date_col not in frame.columns:
            raise InvalidEngineRequestError(
                f"Legacy input frame for symbol={symbol!r} missing required column {trade_date_col!r}."
            )

        prepared = frame.copy()
        trade_dates = pd.to_datetime(prepared[trade_date_col], errors="raise")
        prepared = prepared.copy()
        if prepared.empty:
            return prepared

        prepared[trade_date_col] = trade_dates.to_numpy()
        if symbol_col not in prepared.columns:
            prepared[symbol_col] = symbol
        else:
            symbols = prepared[symbol_col].fillna("").astype(str).str.strip()
            prepared[symbol_col] = symbols.mask(symbols.eq(""), symbol)

        prepared = prepared.sort_values(trade_date_col, kind="mergesort").reset_index(drop=True)
        return prepared

    def _prepare_output_frame_for_intents(
        self,
        *,
        output: pd.DataFrame,
        symbol: str,
        run_spec: "RunSpec",
        market_data: "MarketDataBundle",
    ) -> pd.DataFrame:
        if not _has_raw_signal_columns(output, columns=self.columns):
            return output

        apply_time_ok = self._resolve_apply_time_ok()
        if apply_time_ok:
            output = self._ensure_time_ok_for_raw_signals(
                output=output,
                fallback_symbol=symbol,
            )

        return build_legacy_state_machine_signal_frame(
            output,
            columns=self.columns,
            start_date=run_spec.start_date,
            end_date=run_spec.end_date,
            calendar_trade_dates=tuple(getattr(getattr(market_data, "calendar", None), "trade_dates", ()) or ()),
            apply_time_ok=apply_time_ok,
            shift_t1_sell=bool(self.shift_t1_sell),
            allow_terminal_buy=self._resolve_allow_terminal_buy(run_spec),
        )

    def _ensure_time_ok_for_raw_signals(
        self,
        *,
        output: pd.DataFrame,
        fallback_symbol: str,
    ) -> pd.DataFrame:
        cols = self.columns
        if cols.time_ok is None:
            raise InvalidEngineRequestError(
                "Legacy signal adapter cannot apply index timing because time_ok column mapping is disabled."
            )
        if cols.time_ok in output.columns:
            return output

        build_time_ok = getattr(self.legacy_strategy, "build_time_ok", None)
        if not callable(build_time_ok):
            raise InvalidEngineRequestError(
                "Legacy strategy declares use_index_timing but raw signal output has no time_ok column "
                "and no callable build_time_ok(stock_code)."
            )

        timing_frame = build_time_ok(_single_symbol_from_frame(output, cols.symbol, fallback=fallback_symbol))
        if not isinstance(timing_frame, pd.DataFrame):
            raise InvalidEngineRequestError("legacy build_time_ok(stock_code) must return pandas.DataFrame.")

        timing = _normalize_time_ok_frame(
            timing_frame,
            trade_date_col=cols.trade_date,
            time_ok_col=cols.time_ok,
        )
        out = output.copy()
        if cols.trade_date not in out.columns:
            raise InvalidEngineRequestError(
                f"Legacy trade_function raw signal output missing columns: {[cols.trade_date]}"
            )
        out[cols.trade_date] = pd.to_datetime(out[cols.trade_date], errors="raise")
        lookup = pd.Series(
            timing[cols.time_ok].to_numpy(dtype=bool),
            index=timing[cols.trade_date],
        )
        out[cols.time_ok] = out[cols.trade_date].dt.normalize().map(lookup).fillna(False).to_numpy(dtype=bool)
        return out

    def _resolve_apply_time_ok(self) -> bool:
        if self.apply_time_ok is not None:
            return bool(self.apply_time_ok)
        meta = getattr(self.legacy_strategy, "STRATEGY_META", None)
        return bool(isinstance(meta, dict) and meta.get("use_index_timing", False))

    def _resolve_allow_terminal_buy(self, run_spec: "RunSpec") -> bool:
        if self.allow_terminal_buy is not None:
            return bool(self.allow_terminal_buy)
        timing = str(getattr(getattr(run_spec, "execution_timing", None), "value", "") or "").strip().lower()
        return timing == "close"

    @staticmethod
    def _intent_in_run_window(
        *,
        intent: SignalIntent,
        run_spec: "RunSpec",
    ) -> bool:
        trade_date = pd.Timestamp(intent.trade_date)
        start = pd.Timestamp(run_spec.start_date)
        end = pd.Timestamp(run_spec.end_date)
        return bool(start <= trade_date <= end)


def _normalize_direction(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except TypeError:
        pass

    text = str(value).strip().lower()
    if text in {"", "buy", "sell"}:
        return text
    raise InvalidEngineRequestError(f"Legacy trade_function output has invalid direction={value!r}.")


def _has_raw_signal_columns(frame: pd.DataFrame, *, columns: LegacySignalAdapterColumns) -> bool:
    return columns.buy_raw in frame.columns and columns.sell_raw in frame.columns


def build_legacy_state_machine_signal_frame(
    frame: pd.DataFrame,
    *,
    columns: LegacySignalAdapterColumns | None = None,
    start_date: str,
    end_date: str,
    calendar_trade_dates: tuple[str, ...] = (),
    apply_time_ok: bool = False,
    shift_t1_sell: bool = False,
    allow_terminal_buy: bool = False,
) -> pd.DataFrame:
    """Normalize legacy raw buy/sell columns into one holding-state direction stream."""
    cols = columns or LegacySignalAdapterColumns()
    required = {cols.trade_date, cols.buy_raw, cols.sell_raw}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise InvalidEngineRequestError(f"Legacy trade_function raw signal output missing columns: {missing}")
    if frame.empty:
        return frame

    out = frame.copy()
    out[cols.trade_date] = pd.to_datetime(out[cols.trade_date], errors="raise")
    sort_cols = [cols.trade_date]
    if cols.symbol in out.columns:
        sort_cols.append(cols.symbol)
    out = out.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)

    buy_raw = _coerce_bool_series(out[cols.buy_raw])
    sell_raw = _coerce_bool_series(out[cols.sell_raw])
    if apply_time_ok and cols.time_ok is not None and cols.time_ok in out.columns:
        buy_raw = buy_raw & _coerce_bool_series(out[cols.time_ok])

    trade_dates = out[cols.trade_date]
    window_mask = (trade_dates >= pd.Timestamp(start_date)) & (trade_dates <= pd.Timestamp(end_date))
    buy_raw = buy_raw & window_mask
    sell_raw = sell_raw & window_mask
    if not allow_terminal_buy:
        terminal_cutoff = _last_trade_date_in_window(
            calendar_trade_dates=calendar_trade_dates,
            start_date=start_date,
            end_date=end_date,
        )
        buy_raw = buy_raw & (trade_dates < terminal_cutoff)

    buy_trade, sell_trade = _apply_legacy_state_machine(
        buy_raw.tolist(),
        sell_raw.tolist(),
        shift_t1_sell=bool(shift_t1_sell),
        allow_terminal_buy=bool(allow_terminal_buy),
    )
    directions = [""] * len(out)
    for idx, is_buy in enumerate(buy_trade):
        if is_buy:
            directions[idx] = "buy"
    for idx, is_sell in enumerate(sell_trade):
        if is_sell:
            directions[idx] = "sell"

    out[cols.buy] = buy_trade
    out[cols.sell] = sell_trade
    out[cols.direction] = directions
    out["legacy_direction_source"] = "raw_state_machine"
    return out


def _last_trade_date_in_window(
    *,
    calendar_trade_dates: tuple[str, ...],
    start_date: str,
    end_date: str,
) -> pd.Timestamp:
    if not calendar_trade_dates:
        return pd.Timestamp(end_date)
    dates = pd.to_datetime(list(calendar_trade_dates), errors="raise")
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    in_window = [pd.Timestamp(value) for value in dates if start <= pd.Timestamp(value) <= end]
    if not in_window:
        return end
    return max(in_window)


def _single_symbol_from_frame(frame: pd.DataFrame, symbol_col: str, *, fallback: str) -> str:
    if symbol_col not in frame.columns:
        return _resolve_symbol(fallback, field_name=symbol_col)

    symbols = frame[symbol_col].dropna().astype(str).str.strip()
    symbols = symbols.loc[symbols.ne("")]
    unique = tuple(dict.fromkeys(symbols.tolist()))
    if len(unique) == 1:
        return unique[0]
    return _resolve_symbol(fallback, field_name=symbol_col)


def _normalize_time_ok_frame(
    frame: pd.DataFrame,
    *,
    trade_date_col: str,
    time_ok_col: str,
) -> pd.DataFrame:
    required = {trade_date_col, time_ok_col}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise InvalidEngineRequestError(f"legacy build_time_ok output missing columns: {missing}")
    if frame.empty:
        raise InvalidEngineRequestError("legacy build_time_ok output must not be empty.")

    normalized = frame.loc[:, [trade_date_col, time_ok_col]].copy()
    normalized[trade_date_col] = pd.to_datetime(normalized[trade_date_col], errors="raise").dt.normalize()
    normalized[time_ok_col] = _coerce_bool_series(normalized[time_ok_col]).to_numpy(dtype=bool)
    return (
        normalized.sort_values(trade_date_col, kind="mergesort")
        .drop_duplicates(subset=[trade_date_col], keep="last")
        .reset_index(drop=True)
    )


def _coerce_bool_series(series: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(series):
        return series.fillna(False).astype(bool)
    normalized = series.fillna(False)
    if pd.api.types.is_numeric_dtype(normalized):
        return normalized.astype(float).ne(0.0)
    text = normalized.astype(str).str.strip().str.lower()
    return text.isin({"1", "true", "t", "yes", "y", "buy", "sell"})


def _apply_legacy_state_machine(
    buy_raw: list[bool],
    sell_raw: list[bool],
    *,
    shift_t1_sell: bool,
    allow_terminal_buy: bool,
) -> tuple[list[bool], list[bool]]:
    if len(buy_raw) != len(sell_raw):
        raise InvalidEngineRequestError("buy_raw and sell_raw length mismatch.")
    n = len(buy_raw)
    buy_trade = [False] * n
    sell_trade = [False] * n
    in_trade = False
    buy_pos = -1
    blocked_buy_pos = -1

    for idx in range(n):
        if idx == blocked_buy_pos:
            blocked_buy_pos = -1
            if buy_raw[idx]:
                continue

        if not in_trade:
            if buy_raw[idx] and (idx < n - 1 or allow_terminal_buy):
                buy_trade[idx] = True
                in_trade = True
                buy_pos = idx
            continue

        if buy_pos < 0:
            in_trade = False
            continue

        if sell_raw[idx] and idx > buy_pos:
            if shift_t1_sell and idx == buy_pos + 1:
                shift_pos = idx + 1
                if shift_pos < n:
                    sell_trade[shift_pos] = True
                    blocked_buy_pos = shift_pos
                else:
                    sell_trade[idx] = True
            else:
                sell_trade[idx] = True
            in_trade = False
            buy_pos = -1

    return buy_trade, sell_trade


def _normalize_trade_date(value: Any) -> str:
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp):
        raise InvalidEngineRequestError("Legacy trade_function output has empty trade_date.")
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_convert(None)
    return timestamp.strftime("%Y-%m-%d")


def _resolve_symbol(value: Any, *, field_name: str) -> str:
    if value is None:
        raise InvalidEngineRequestError(f"Legacy trade_function output has empty {field_name!r}.")

    text = str(value).strip()
    if not text:
        raise InvalidEngineRequestError(f"Legacy trade_function output has empty {field_name!r}.")
    return text


def _coerce_required_float(value: Any, *, field_name: str) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(
            f"Legacy trade_function output column {field_name!r} must be numeric."
        ) from exc

    if pd.isna(numeric):
        raise InvalidEngineRequestError(f"Legacy trade_function output column {field_name!r} must be non-null.")
    return numeric


def _coerce_optional_float(value: Any, *, field_name: str) -> float | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass

    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"Legacy trade_function output column {field_name!r} must be numeric.") from exc


def _intent_side_from_direction(direction: str) -> IntentSide:
    if direction == "buy":
        return IntentSide.LONG
    if direction == "sell":
        return IntentSide.EXIT_LONG
    raise InvalidEngineRequestError(f"Unsupported normalized legacy direction={direction!r}.")


__all__ = [
    "LegacyFrameProvider",
    "LegacySignalAdapter",
    "LegacySignalAdapterColumns",
    "LegacyStrategyLike",
    "LegacyTradeFunction",
    "build_legacy_state_machine_signal_frame",
    "convert_legacy_trade_frame_to_intents",
    "default_legacy_frame_provider",
    "resolve_legacy_trade_function",
]
