from __future__ import annotations

import pandas as pd
import pytest

from strategies.advanced import AdvancedStrategySpec, AuxiliaryDataSpec, ReferenceSeriesSpec
from strategies.point_in_time import (
    StrategyDataInputs,
    align_reference_series,
    apply_declared_data_inputs,
    point_in_time_join,
    point_in_time_join_many,
)


pytestmark = pytest.mark.unit


def _panel() -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "trade_date": ["2024-01-03", "2024-01-02", "2024-01-04", "2024-01-03"],
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ", "BBB.SZ"],
            "open": [10.0, 20.0, 11.0, 21.0],
            "high": [10.5, 20.5, 11.5, 21.5],
            "low": [9.5, 19.5, 10.5, 20.5],
            "close": [10.2, 20.2, 11.2, 21.2],
            "volume": [100.0, 200.0, 110.0, 210.0],
        },
        index=[8, 3, 5, 1],
    )
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    frame.attrs["source"] = "contract-fixture"
    return frame


def _spec(**overrides: object) -> dict[str, object]:
    spec: dict[str, object] = {
        "dataset": "fundamentals",
        "fields": ["quality"],
        "key_columns": ["stock_code"],
        "available_at_column": "published_at",
        "available_at_output_col": "fundamentals_available_at",
        "join_policy": "asof_backward",
        "required": True,
    }
    spec.update(overrides)
    return spec


def test_point_in_time_join_is_keyed_backward_asof_without_future_leakage() -> None:
    panel = _panel()
    auxiliary = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "published_at": ["2024-01-02", "2024-01-05", "2024-01-03"],
            "quality": [1.0, 99.0, 2.0],
        }
    )

    joined = point_in_time_join(panel, auxiliary, _spec())

    assert joined["quality"].iloc[[0, 2, 3]].tolist() == [1.0, 1.0, 2.0]
    assert pd.isna(joined["quality"].iloc[1])
    available = joined["fundamentals_available_at"]
    assert (available.dropna() <= joined.loc[available.notna(), "trade_date"]).all()
    assert 99.0 not in joined["quality"].dropna().tolist()


def test_point_in_time_join_exact_only_matches_same_date() -> None:
    panel = _panel()
    auxiliary = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "published_at": ["2024-01-03", "2024-01-03"],
            "quality": [1.0, 2.0],
        }
    )

    joined = point_in_time_join(panel, auxiliary, _spec(join_policy="exact"))

    assert joined["quality"].tolist()[0] == 1.0
    assert pd.isna(joined["quality"].tolist()[1])
    assert pd.isna(joined["quality"].tolist()[2])
    assert joined["quality"].tolist()[3] == 2.0


def test_point_in_time_join_rejects_duplicate_normalized_key_date() -> None:
    auxiliary = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "published_at": ["2024-01-02 08:00", "2024-01-02 18:00"],
            "quality": [1.0, 2.0],
        }
    )

    with pytest.raises(ValueError, match=r"duplicate normalized key\+available_at"):
        point_in_time_join(_panel(), auxiliary, _spec())


def test_point_in_time_join_required_data_must_be_present_and_available() -> None:
    empty = pd.DataFrame(columns=["stock_code", "published_at", "quality"])
    future_only = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "published_at": ["2025-01-01", "2025-01-01"],
            "quality": [1.0, 2.0],
        }
    )

    with pytest.raises(ValueError, match="required auxiliary dataset is empty"):
        point_in_time_join(_panel(), empty, _spec())
    with pytest.raises(ValueError, match="no records available"):
        point_in_time_join(_panel(), future_only, _spec())


def test_point_in_time_join_preserves_rows_order_index_ohlcv_and_attrs() -> None:
    panel = _panel()
    before = panel.copy(deep=True)
    auxiliary = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "published_at": ["2024-01-01", "2024-01-01"],
            "quality": [1.0, 2.0],
        }
    )

    joined = point_in_time_join(panel, auxiliary, _spec())

    pd.testing.assert_frame_equal(joined.loc[:, before.columns], before)
    assert joined.index.equals(before.index)
    assert len(joined) == len(before)
    assert joined.attrs == before.attrs


def test_point_in_time_join_many_aligns_each_reference_date_independently() -> None:
    panel = _panel()
    fundamentals = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "published_at": ["2024-01-02", "2024-01-02"],
            "quality": [1.0, 2.0],
        }
    )
    risk = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "published_at": ["2024-01-04", "2024-01-03"],
            "risk_score": [0.1, 0.2],
        }
    )

    joined = point_in_time_join_many(
        panel,
        [
            (_spec(), fundamentals),
            (
                _spec(
                    dataset="risk",
                    fields=["risk_score"],
                    available_at_output_col="risk_available_at",
                ),
                risk,
            ),
        ],
    )

    assert joined["quality"].tolist() == [1.0, 2.0, 1.0, 2.0]
    assert pd.isna(joined.loc[8, "risk_score"])
    assert pd.isna(joined.loc[3, "risk_score"])
    assert joined.loc[5, "risk_score"] == 0.1
    assert joined.loc[1, "risk_score"] == 0.2
    risk_dates = joined["risk_available_at"]
    assert (risk_dates.dropna() <= joined.loc[risk_dates.notna(), "trade_date"]).all()


def test_strategy_data_inputs_normalize_and_validate_nested_mappings() -> None:
    frame = pd.DataFrame({"value": [1]})
    empty = StrategyDataInputs.from_value(None)
    assert dict(empty.auxiliary) == {}
    assert dict(empty.references) == {}
    assert StrategyDataInputs.from_value(empty) is empty

    resolved = StrategyDataInputs.from_value(
        {
            "auxiliary": {" fundamentals ": frame},
            "references": {"csi300": frame},
        }
    )
    assert list(resolved.auxiliary) == ["fundamentals"]
    assert list(resolved.references) == ["CSI300"]

    with pytest.raises(TypeError, match="mapping or StrategyDataInputs"):
        StrategyDataInputs.from_value([])
    with pytest.raises(TypeError, match="must be mappings"):
        StrategyDataInputs.from_value({"auxiliary": []})
    with pytest.raises(ValueError, match="empty key"):
        StrategyDataInputs.from_value({"auxiliary": {" ": frame}})
    with pytest.raises(ValueError, match="duplicate strategy data input"):
        StrategyDataInputs.from_value({"auxiliary": {"risk": frame, " risk ": frame}})
    with pytest.raises(TypeError, match="must be a pandas.DataFrame"):
        StrategyDataInputs.from_value({"references": {"csi300": object()}})


def test_point_in_time_join_rejects_invalid_keys_dates_columns_and_outputs() -> None:
    panel = _panel()
    auxiliary = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ"],
            "published_at": ["2024-01-01"],
            "quality": [1.0],
        }
    )

    with pytest.raises(TypeError, match="pandas.DataFrame"):
        point_in_time_join(panel, object(), _spec())
    with pytest.raises(ValueError, match="price panel is missing"):
        point_in_time_join(panel.drop(columns="stock_code"), auxiliary, _spec())
    with pytest.raises(ValueError, match="auxiliary data is missing"):
        point_in_time_join(panel, auxiliary.drop(columns="quality"), _spec())
    with pytest.raises(ValueError, match="output columns already exist"):
        point_in_time_join(panel.assign(quality=0.0), auxiliary, _spec())
    with pytest.raises(ValueError, match="null point-in-time keys"):
        point_in_time_join(panel.assign(stock_code=None), auxiliary, _spec())
    with pytest.raises(ValueError, match="null point-in-time keys"):
        point_in_time_join(panel, auxiliary.assign(stock_code=None), _spec())
    with pytest.raises(ValueError, match="panel.trade_date contains null dates"):
        point_in_time_join(panel.assign(trade_date=None), auxiliary, _spec())
    with pytest.raises(ValueError, match="fundamentals.published_at contains null dates"):
        point_in_time_join(panel, auxiliary.assign(published_at=None), _spec())


def test_point_in_time_join_supports_optional_empty_keyless_and_empty_panel_inputs() -> None:
    panel = _panel()
    optional_empty = pd.DataFrame(columns=["published_at", "quality"])
    optional = point_in_time_join(
        panel,
        optional_empty,
        _spec(
            key_columns=[],
            required=False,
            available_at_output_col="",
        ),
    )
    assert optional["quality"].isna().all()
    assert "fundamentals_available_at" not in optional

    reference = pd.DataFrame(
        {
            "published_at": ["2024-01-02", "2024-01-04"],
            "quality": [1.0, 2.0],
        }
    )
    aligned = point_in_time_join(
        panel,
        reference,
        _spec(key_columns=[]),
    )
    assert aligned["quality"].tolist() == [1.0, 1.0, 2.0, 1.0]

    empty_panel = panel.iloc[0:0].copy()
    empty_result = point_in_time_join(empty_panel, reference, _spec(key_columns=[]))
    assert empty_result.empty
    assert list(empty_result.index) == []
    assert str(empty_result["fundamentals_available_at"].dtype) == "datetime64[ns]"


def test_point_in_time_join_supports_multiple_key_columns() -> None:
    panel = _panel().assign(industry=["tech", "bank", "tech", "bank"])
    auxiliary = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "industry": ["tech", "bank"],
            "published_at": ["2024-01-01", "2024-01-01"],
            "quality": [1.0, 2.0],
        }
    )

    joined = point_in_time_join(
        panel,
        auxiliary,
        _spec(key_columns=["stock_code", "industry"]),
    )

    assert joined["quality"].tolist() == [1.0, 2.0, 1.0, 2.0]


def test_reference_series_alignment_filters_symbol_and_rejects_bad_inputs() -> None:
    panel = _panel()
    spec = ReferenceSeriesSpec.from_value(
        {
            "name": "benchmark",
            "symbol": "CSI300",
            "fields": ["close"],
            "output_prefix": "benchmark_",
        }
    )
    reference = pd.DataFrame(
        {
            "symbol": ["OTHER", "CSI300", "CSI300"],
            "trade_date": ["2024-01-02", "2024-01-02", "2024-01-04"],
            "close": [99.0, 1.0, 2.0],
        }
    )

    aligned = align_reference_series(panel, reference, spec)
    assert aligned["benchmark_close"].tolist() == [1.0, 1.0, 2.0, 1.0]
    assert (aligned["benchmark_available_at"].dropna() <= aligned["trade_date"]).all()

    without_symbol = align_reference_series(
        panel,
        reference.drop(columns="symbol").iloc[1:].copy(),
        spec.to_dict(),
    )
    assert without_symbol["benchmark_close"].tolist() == [1.0, 1.0, 2.0, 1.0]

    with pytest.raises(ValueError, match="contains no rows"):
        align_reference_series(panel, reference.assign(symbol="OTHER"), spec)
    with pytest.raises(ValueError, match="missing columns"):
        align_reference_series(panel, reference.drop(columns="close"), spec)


def test_reference_series_alignment_honors_later_visibility_without_future_leakage() -> None:
    panel = _panel()
    spec = ReferenceSeriesSpec.from_value(
        {
            "name": "benchmark",
            "symbol": "CSI300",
            "fields": ["close"],
            "output_prefix": "benchmark_",
        }
    )
    reference = pd.DataFrame(
        {
            "symbol": ["CSI300", "CSI300", "CSI300"],
            "trade_date": ["2024-01-02", "2024-01-02", "2024-01-04"],
            "available_at": ["2024-01-02", "2024-01-03", "2024-01-05"],
            "close": [100.0, 101.0, 104.0],
        }
    )

    aligned = align_reference_series(panel, reference, spec)

    assert aligned["benchmark_close"].tolist() == [101.0, 100.0, 101.0, 101.0]
    assert aligned["benchmark_available_at"].tolist() == list(
        pd.to_datetime(["2024-01-03", "2024-01-02", "2024-01-03", "2024-01-03"])
    )


def test_apply_declared_data_inputs_enforces_required_sources_and_order() -> None:
    auxiliary_spec = AuxiliaryDataSpec.from_value(_spec())
    optional_spec = AuxiliaryDataSpec.from_value(
        _spec(dataset="optional", fields=["optional_score"], required=False)
    )
    reference_spec = ReferenceSeriesSpec.from_value(
        {
            "name": "benchmark",
            "symbol": "CSI300",
            "fields": ["close"],
            "output_prefix": "benchmark_",
        }
    )
    advanced = AdvancedStrategySpec(
        auxiliary_data=(auxiliary_spec, optional_spec),
        reference_series=(reference_spec,),
    )
    fundamentals = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "published_at": ["2024-01-01", "2024-01-01"],
            "quality": [1.0, 2.0],
        }
    )
    benchmark = pd.DataFrame(
        {
            "trade_date": ["2024-01-01", "2024-01-04"],
            "close": [100.0, 102.0],
        }
    )

    with pytest.raises(TypeError, match="advanced must be"):
        apply_declared_data_inputs(_panel(), object(), None)
    with pytest.raises(ValueError, match="required auxiliary dataset was not supplied"):
        apply_declared_data_inputs(_panel(), advanced, {"references": {"CSI300": benchmark}})
    with pytest.raises(ValueError, match="required reference series was not supplied"):
        apply_declared_data_inputs(
            _panel(),
            advanced,
            {"auxiliary": {"fundamentals": fundamentals}},
        )

    joined = apply_declared_data_inputs(
        _panel(),
        advanced,
        {
            "auxiliary": {"fundamentals": fundamentals},
            "references": {"csi300": benchmark},
        },
    )
    assert joined["quality"].tolist() == [1.0, 2.0, 1.0, 2.0]
    assert joined["benchmark_close"].tolist() == [100.0, 100.0, 102.0, 100.0]
    assert list(point_in_time_join_many(_panel(), [])) == list(_panel())
