"""Native panel-signal adapter for Engine V2 strategies."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, TYPE_CHECKING

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.enums import IntentSide
from engine_v2.domain.intents import SignalIntent

if TYPE_CHECKING:
    from engine_v2.api.models import RunSpec
    from engine_v2.data.bundle import MarketDataBundle


PanelSignalFunction = Callable[[pd.DataFrame], pd.DataFrame]
PRICE_PANEL_METADATA_KEY = "price_panel"


class PanelSignalStrategyLike(Protocol):
    """Strategy surface for native panel-wide signal generation."""

    def build_v2_signals(self, panel: pd.DataFrame) -> pd.DataFrame: ...


@dataclass(frozen=True, slots=True)
class PanelSignalAdapterColumns:
    trade_date: str = "trade_date"
    symbol: str = "stock_code"
    side: str = "side"
    direction: str = "direction"
    score: str = "score"
    strength: str | None = "strength"


@dataclass(slots=True)
class PanelSignalAdapter:
    """
    Adapt a strategy-level panel signal hook to Engine V2 ``SignalIntent``.

    This is the preferred V2-native bridge for Codex/template-authored
    strategies. It expects the strategy to work on the full market panel and
    return only event rows where possible.
    """

    strategy: PanelSignalStrategyLike | object
    signal_builder: PanelSignalFunction | None = None
    columns: PanelSignalAdapterColumns = field(default_factory=PanelSignalAdapterColumns)

    def generate_intents(
        self,
        *,
        run_spec: "RunSpec",
        market_data: "MarketDataBundle",
    ) -> tuple[SignalIntent, ...]:
        builder = resolve_panel_signal_function(self.strategy, explicit=self.signal_builder)
        panel = build_panel_from_market_data(run_spec=run_spec, market_data=market_data)
        signals = builder(panel)
        if not isinstance(signals, pd.DataFrame):
            raise InvalidEngineRequestError("native panel signal hook must return pandas.DataFrame.")
        return convert_panel_signal_frame_to_intents(signals, columns=self.columns, run_spec=run_spec)


def resolve_panel_signal_function(
    strategy: object,
    *,
    explicit: PanelSignalFunction | None = None,
) -> PanelSignalFunction:
    if callable(explicit):
        return explicit
    for name in ("build_v2_signals", "build_signals", "build_panel_signals"):
        candidate = getattr(strategy, name, None)
        if callable(candidate):
            return candidate
    raise InvalidEngineRequestError(
        "PanelSignalAdapter requires build_v2_signals(panel), build_signals(panel), or build_panel_signals(panel)."
    )


def supports_native_panel_signals(strategy: object) -> bool:
    return any(callable(getattr(strategy, name, None)) for name in ("build_v2_signals", "build_signals"))


def build_panel_from_market_data(
    *,
    run_spec: "RunSpec",
    market_data: "MarketDataBundle",
) -> pd.DataFrame:
    metadata_panel = _metadata_price_panel(market_data)
    if metadata_panel is not None:
        return _prepare_panel(metadata_panel, run_spec=run_spec)

    frames = getattr(getattr(market_data, "prices", None), "frames", None)
    if not isinstance(frames, Mapping):
        raise InvalidEngineRequestError("MarketDataBundle.prices.frames must be a mapping for panel signals.")

    pieces: list[pd.DataFrame] = []
    for symbol in sorted(tuple(run_spec.universe), key=str.casefold):
        frame = frames.get(symbol)
        if frame is None:
            continue
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(
                f"MarketDataBundle.prices.frames[{symbol!r}] must be a pandas.DataFrame."
            )
        if frame.empty:
            continue
        work = frame.copy()
        if "stock_code" not in work.columns:
            work["stock_code"] = symbol
        else:
            codes = work["stock_code"].fillna("").astype(str).str.strip()
            work["stock_code"] = codes.mask(codes.eq(""), symbol)
        pieces.append(work)

    if not pieces:
        return pd.DataFrame(columns=["trade_date", "stock_code"])
    panel = pd.concat(pieces, ignore_index=True)
    return _prepare_panel(panel, run_spec=run_spec)


def _metadata_price_panel(market_data: "MarketDataBundle") -> pd.DataFrame | None:
    universe_info = getattr(market_data, "universe_info", None)
    metadata = getattr(universe_info, "metadata", None)
    if not isinstance(metadata, Mapping):
        return None
    panel = metadata.get(PRICE_PANEL_METADATA_KEY)
    if panel is None:
        return None
    if not isinstance(panel, pd.DataFrame):
        raise InvalidEngineRequestError("MarketDataBundle.universe_info.metadata['price_panel'] must be DataFrame.")
    return panel


def _prepare_panel(panel: pd.DataFrame, *, run_spec: "RunSpec") -> pd.DataFrame:
    if "trade_date" not in panel.columns or "stock_code" not in panel.columns:
        raise InvalidEngineRequestError("panel signal input is missing trade_date/stock_code columns.")
    panel = panel.copy()
    if panel.empty:
        return panel.loc[:, list(panel.columns)]

    canonical_universe = {symbol.casefold(): symbol for symbol in sorted(tuple(run_spec.universe), key=str.casefold)}
    panel["trade_date"] = pd.to_datetime(panel["trade_date"], errors="raise")
    panel["stock_code"] = panel["stock_code"].astype(str).str.strip()
    if canonical_universe:
        codes = panel["stock_code"].str.casefold()
        panel = panel.loc[codes.isin(canonical_universe)].copy()
        if panel.empty:
            return pd.DataFrame(columns=list(panel.columns))
        panel["stock_code"] = codes.loc[panel.index].map(canonical_universe)
    return panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)


def convert_panel_signal_frame_to_intents(
    signals: pd.DataFrame,
    *,
    columns: PanelSignalAdapterColumns | None = None,
    run_spec: "RunSpec",
) -> tuple[SignalIntent, ...]:
    cols = columns or PanelSignalAdapterColumns()
    side_col = _resolve_side_column(signals, columns=cols)
    required = {cols.trade_date, cols.symbol, side_col}
    missing = sorted(required - set(signals.columns), key=str.casefold)
    if missing:
        raise InvalidEngineRequestError(f"native panel signals missing columns: {missing}")
    if signals.empty:
        return ()

    normalized = signals.copy()
    normalized[cols.trade_date] = pd.to_datetime(normalized[cols.trade_date], errors="raise")
    normalized[cols.symbol] = normalized[cols.symbol].astype(str).str.strip()
    normalized = normalized.loc[normalized[cols.symbol].ne("")]
    if normalized.empty:
        return ()
    normalized = normalized.sort_values([cols.trade_date, cols.symbol], kind="mergesort").reset_index(drop=True)

    start = pd.Timestamp(run_spec.start_date)
    end = pd.Timestamp(run_spec.end_date)
    trade_dates = normalized[cols.trade_date]
    normalized = normalized.loc[(trade_dates >= start) & (trade_dates <= end)].reset_index(drop=True)
    if normalized.empty:
        return ()

    excluded = {cols.trade_date, cols.symbol, cols.score, side_col}
    if cols.strength is not None:
        excluded.add(cols.strength)
    if side_col != cols.direction:
        excluded.add(cols.direction)

    intents: list[SignalIntent] = []
    for index, row in enumerate(normalized.to_dict(orient="records")):
        side = _normalize_side(row.get(side_col))
        if side is None:
            continue
        trade_date = _normalize_trade_date(row.get(cols.trade_date))
        symbol = str(row.get(cols.symbol) or "").strip()
        if not symbol:
            raise InvalidEngineRequestError("native panel signal row has empty stock_code.")
        score = _coerce_float(row.get(cols.score, 1.0), field_name=cols.score)
        strength = _coerce_optional_float(
            row.get(cols.strength) if cols.strength is not None else None,
            field_name=cols.strength or "strength",
        )
        metadata = {key: value for key, value in row.items() if key not in excluded}
        metadata["native_panel_signal_index"] = index
        intents.append(
            SignalIntent(
                trade_date=trade_date,
                symbol=symbol,
                side=side,
                score=score,
                strength=strength,
                metadata=metadata,
            )
        )
    return tuple(intents)


def _resolve_side_column(frame: pd.DataFrame, *, columns: PanelSignalAdapterColumns) -> str:
    if columns.side in frame.columns:
        return columns.side
    if columns.direction in frame.columns:
        return columns.direction
    return columns.side


def _normalize_side(value: Any) -> IntentSide | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    text = str(value).strip().lower()
    if text in {"", "none", "hold", "flat"}:
        return None
    if text in {"long", "buy"}:
        return IntentSide.LONG
    if text in {"exit_long", "sell"}:
        return IntentSide.EXIT_LONG
    if text in {"short", "sell_short", "short_sell"}:
        return IntentSide.SHORT
    if text in {"exit_short", "cover", "buy_to_cover"}:
        return IntentSide.EXIT_SHORT
    raise InvalidEngineRequestError(f"native panel signal has invalid side={value!r}.")


def _normalize_trade_date(value: Any) -> str:
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp):
        raise InvalidEngineRequestError("native panel signal row has empty trade_date.")
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_convert(None)
    return timestamp.strftime("%Y-%m-%d")


def _coerce_float(value: Any, *, field_name: str) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"native panel signal column {field_name!r} must be numeric.") from exc
    if pd.isna(numeric):
        raise InvalidEngineRequestError(f"native panel signal column {field_name!r} must be non-null.")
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
        raise InvalidEngineRequestError(f"native panel signal column {field_name!r} must be numeric.") from exc


__all__ = [
    "PanelSignalAdapter",
    "PanelSignalAdapterColumns",
    "PanelSignalFunction",
    "PRICE_PANEL_METADATA_KEY",
    "build_panel_from_market_data",
    "convert_panel_signal_frame_to_intents",
    "resolve_panel_signal_function",
    "supports_native_panel_signals",
]
