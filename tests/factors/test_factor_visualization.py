"""Tests for factor visualization module."""

import base64
from dataclasses import replace

import matplotlib
import pytest

from factor_runtime.contracts import FactorMetrics, FactorRunResult
from factor_runtime.visualization import (
    create_factor_dashboard,
    plot_factor_comparison,
    plot_factor_correlation_matrix,
    plot_ic_time_series,
    plot_layer_returns_heatmap,
)


@pytest.fixture
def sample_result(tmp_path):
    """Create a sample factor result with daily records."""
    from factor_runtime.contracts import FactorDefinition, FactorEvaluationSpec
    from quant_runtime.contracts import RunContract
    from quant_runtime.stores import FeatureRef

    run_contract = RunContract(
        dataset_id="test_panel",
        start_date="2024-01-01",
        end_date="2024-03-31",
        horizons=(1, 5),
        quantiles=5,
        minimum_breadth=5,
        factor_direction=1,
    )

    definition = FactorDefinition(
        name="test_momentum",
        primary=FeatureRef(name="momentum", node_id="m20", dtype="float64"),
        direction=1,
        evaluation=FactorEvaluationSpec(horizons=(1, 5), quantiles=5, minimum_breadth=5),
        family="momentum",
        title="Test Momentum",
        hypothesis="Test hypothesis",
    )

    # Create daily records for 90 days
    daily_records = []
    for i in range(90):
        date = f"2024-01-{(i % 31) + 1:02d}"
        daily_records.append(
            {
                "trade_date": date,
                "horizon": 1,
                "ic": 0.03 + (i % 10) * 0.01,
                "rank_ic": 0.04 + (i % 10) * 0.01,
                "long_short_return": 0.002 + (i % 10) * 0.001,
            }
        )

    # Create layer records
    layer_records = []
    for i in range(90):
        date = f"2024-01-{(i % 31) + 1:02d}"
        for quantile in range(1, 6):
            layer_records.append(
                {
                    "trade_date": date,
                    "horizon": 1,
                    "quantile": quantile,
                    "mean_return": 0.001 * quantile + (i % 10) * 0.0001,
                    "count": 100,
                }
            )

    metrics = (
        FactorMetrics(
            horizon=1,
            mean_ic=0.03,
            mean_rank_ic=0.04,
            ic_ir=0.8,
            rank_ic_ir=1.0,
            mean_long_short=0.002,
            valid_dates=90,
            total_dates=90,
            coverage=0.95,
            positive_ic_ratio=0.60,
        ),
    )

    return FactorRunResult(
        run_contract=run_contract,
        factor_definition=definition,
        metrics=metrics,
        daily_records=tuple(daily_records),
        layer_records=tuple(layer_records),
        causality={"status": "passed"},
        exposure_report={"status": "not_requested"},
        classification="Passed",
    )


def test_plot_ic_time_series(sample_result, tmp_path):
    """Test IC time series plotting."""
    output_path = tmp_path / "ic_series.html"

    result = plot_ic_time_series(sample_result, horizon=1, output_path=output_path)

    assert result["status"] == "success"
    assert output_path.exists()
    assert output_path.stat().st_size > 0

    # Check HTML contains expected elements
    html_content = output_path.read_text(encoding="utf-8")
    assert "IC Time Series" in html_content or "ic" in html_content.lower()


def test_plot_layer_returns_heatmap(sample_result, tmp_path):
    """Test layered returns heatmap plotting."""
    output_path = tmp_path / "heatmap.html"

    result = plot_layer_returns_heatmap(sample_result, horizon=1, output_path=output_path)

    assert result["status"] == "success"
    assert output_path.exists()
    assert output_path.stat().st_size > 0

    html_content = output_path.read_text(encoding="utf-8")
    assert "heatmap" in html_content.lower() or "quantile" in html_content.lower()


def test_plot_factor_comparison(sample_result, tmp_path):
    """Test factor comparison plotting."""
    # Create a second result
    result_b = sample_result

    output_path = tmp_path / "comparison.html"

    result = plot_factor_comparison([sample_result, result_b], metric="mean_ic", horizon=1, output_path=output_path)

    assert result["status"] == "success"
    assert output_path.exists()
    assert output_path.stat().st_size > 0


def test_create_factor_dashboard(sample_result, tmp_path):
    """Test complete dashboard creation."""
    output_dir = tmp_path / "dashboard"

    result = create_factor_dashboard(sample_result, output_dir=output_dir)

    assert result["status"] == "success"
    assert output_dir.exists()
    assert (output_dir / "index.html").exists()

    # Check that individual plots were created
    assert len(list(output_dir.glob("*.html"))) >= 2


def test_plot_ic_time_series_no_output(sample_result):
    """Test IC plotting returns HTML string when no output path."""
    result = plot_ic_time_series(sample_result, horizon=1)

    assert result["status"] == "success"
    assert "html" in result
    assert len(result["html"]) > 0


@pytest.mark.parametrize("plot", ["ic", "layers", "comparison", "correlation"])
def test_exports_use_no_gui_and_preserve_host_plot_settings(sample_result, monkeypatch, plot):
    from matplotlib import pyplot

    def forbid_pyplot(*args, **kwargs):
        raise AssertionError("HTML export must not create pyplot windows")

    monkeypatch.setattr(pyplot, "subplots", forbid_pyplot)
    monkeypatch.setitem(matplotlib.rcParams, "backend", "svg")
    existing_figures = pyplot.get_fignums()
    other = replace(sample_result, factor_definition=replace(sample_result.factor_definition, name="other"))
    renderers = {
        "ic": lambda: plot_ic_time_series(sample_result, horizon=1),
        "layers": lambda: plot_layer_returns_heatmap(sample_result, horizon=1),
        "comparison": lambda: plot_factor_comparison([sample_result, other], horizon=1),
        "correlation": lambda: plot_factor_correlation_matrix([sample_result, other], horizon=1),
    }
    with matplotlib.rc_context({"axes.facecolor": "white", "axes.grid": False}):
        rendered = renderers[plot]()
        assert rendered["status"] == "success", rendered
        encoded = rendered["html"].split("base64,", 1)[1].split('"', 1)[0]
        assert base64.b64decode(encoded, validate=True).startswith(b"\x89PNG\r\n\x1a\n")
        assert matplotlib.get_backend() == "svg"
        assert matplotlib.rcParams["axes.facecolor"] == "white"
        assert matplotlib.rcParams["axes.grid"] is False
        assert pyplot.get_fignums() == existing_figures


def test_failed_plot_restores_host_style(sample_result):
    with matplotlib.rc_context({"axes.facecolor": "white", "axes.grid": False}):
        result = plot_ic_time_series(sample_result, horizon=999)
        assert result["status"] == "error"
        assert matplotlib.rcParams["axes.facecolor"] == "white"
        assert matplotlib.rcParams["axes.grid"] is False


def test_plot_missing_horizon(sample_result, tmp_path):
    """Test plotting with missing horizon."""
    output_path = tmp_path / "test.html"

    result = plot_ic_time_series(
        sample_result,
        horizon=999,  # Non-existent horizon
        output_path=output_path,
    )

    assert result["status"] == "error"
    assert "horizon" in result["message"].lower()


def test_plot_empty_daily_records(sample_result, tmp_path):
    """Test plotting with no daily records."""
    from factor_runtime.contracts import FactorRunResult

    # Create result with no daily records
    empty_result = FactorRunResult(
        run_contract=sample_result.run_contract,
        factor_definition=sample_result.factor_definition,
        metrics=sample_result.metrics,
        daily_records=tuple(),
        layer_records=tuple(),
        causality={"status": "passed"},
        exposure_report={"status": "not_requested"},
        classification="Passed",
    )

    output_path = tmp_path / "empty.html"
    result = plot_ic_time_series(empty_result, horizon=1, output_path=output_path)

    assert result["status"] == "error"
    assert "no daily records" in result["message"].lower()
