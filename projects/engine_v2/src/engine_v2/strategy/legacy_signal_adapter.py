"""Bridge legacy ``trade_function(df)`` outputs into V2 signal intents."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, TYPE_CHECKING

import pandas as pd

from engine_v2.api.errors import InvalidEngineRequestError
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

            for intent in convert_legacy_trade_frame_to_intents(
                output,
                columns=self.columns,
                default_score=self.default_score,
                fallback_symbol=symbol,
            ):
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
        start = pd.Timestamp(run_spec.start_date)
        end = pd.Timestamp(run_spec.end_date)
        in_window = (trade_dates >= start) & (trade_dates <= end)

        prepared = prepared.loc[in_window].copy()
        if prepared.empty:
            return prepared

        prepared[trade_date_col] = trade_dates.loc[in_window].to_numpy()
        if symbol_col not in prepared.columns:
            prepared[symbol_col] = symbol
        else:
            symbols = prepared[symbol_col].fillna("").astype(str).str.strip()
            prepared[symbol_col] = symbols.mask(symbols.eq(""), symbol)

        prepared = prepared.sort_values(trade_date_col, kind="mergesort").reset_index(drop=True)
        return prepared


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
    "convert_legacy_trade_frame_to_intents",
    "default_legacy_frame_provider",
    "resolve_legacy_trade_function",
]
