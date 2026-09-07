"""Visualization tools for factor research."""
from __future__ import annotations

import base64
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Literal

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from .contracts import FactorRunResult


# Dark theme colors following design_sense
BACKGROUND = "#0A0D12"
SURFACE = "#0F131C"
TEXT_PRIMARY = "#E5E7EB"
TEXT_SECONDARY = "#9CA3AF"
ACCENT_CYAN = "#38BDF8"
ACCENT_GREEN = "#6EE7B7"
ACCENT_RED = "#F87171"
GRID_COLOR = "#1E2636"


def _render_result(
    builder: Callable[[], Figure],
    *,
    output_path: Path | None,
    title: str,
) -> dict[str, Any]:
    """Render a figure as a portable HTML result for CLI and Web consumers."""
    try:
        figure = builder()
        image = BytesIO()
        figure.savefig(image, format="png", dpi=120, facecolor=BACKGROUND, edgecolor="none")
        encoded = base64.b64encode(image.getvalue()).decode("ascii")
        html = (
            "<!doctype html>\n"
            '<html lang="en"><head><meta charset="utf-8">'
            f"<title>{escape(title)}</title></head>\n"
            f'<body style="background:{BACKGROUND};color:{TEXT_PRIMARY};">'
            f"<h1>{escape(title)}</h1>"
            f'<img alt="{escape(title)}" src="data:image/png;base64,{encoded}">'
            "</body></html>\n"
        )
        if output_path is not None:
            output_path = Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(html, encoding="utf-8")
        return {
            "status": "success",
            "html": html,
            "figure": figure,
            "output_path": str(output_path) if output_path is not None else None,
        }
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "error", "message": str(exc)}


def _setup_dark_style() -> None:
    """Configure matplotlib for dark theme."""
    plt.style.use("dark_background")
    plt.rcParams.update({
        "figure.facecolor": BACKGROUND,
        "axes.facecolor": SURFACE,
        "axes.edgecolor": GRID_COLOR,
        "axes.labelcolor": TEXT_PRIMARY,
        "axes.grid": True,
        "grid.color": GRID_COLOR,
        "grid.alpha": 0.3,
        "text.color": TEXT_PRIMARY,
        "xtick.color": TEXT_SECONDARY,
        "ytick.color": TEXT_SECONDARY,
        "legend.facecolor": SURFACE,
        "legend.edgecolor": GRID_COLOR,
    })


def _plot_ic_time_series_figure(
    result: FactorRunResult,
    horizon: int,
    *,
    metric: Literal["ic", "rank_ic"] = "rank_ic",
    rolling_window: int = 20,
    output_path: Path | None = None,
    figsize: tuple[int, int] = (12, 6),
) -> Figure:
    """Plot IC time series with rolling statistics.

    Args:
        result: Factor evaluation result
        horizon: Horizon to plot
        metric: Which IC metric to plot ('ic' or 'rank_ic')
        rolling_window: Window for rolling mean/std
        output_path: Optional path to save figure
        figsize: Figure size in inches

    Returns:
        Matplotlib Figure object
    """
    _setup_dark_style()

    # Extract daily IC series
    daily_records = [r for r in result.daily_records if r.get("horizon") == horizon]

    if not daily_records:
        raise ValueError(f"No daily records found for horizon {horizon}")

    dates = [r["trade_date"] for r in daily_records]
    ic_values = [r[metric] for r in daily_records]

    # Create DataFrame for rolling stats
    df = pd.DataFrame({"date": dates, metric: ic_values})
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date")

    # Calculate rolling stats
    df["rolling_mean"] = df[metric].rolling(window=rolling_window, min_periods=1).mean()
    df["rolling_std"] = df[metric].rolling(window=rolling_window, min_periods=1).std()
    df["upper_band"] = df["rolling_mean"] + df["rolling_std"]
    df["lower_band"] = df["rolling_mean"] - df["rolling_std"]

    # Create figure
    fig, ax = plt.subplots(figsize=figsize)

    # Plot IC values
    ax.plot(df["date"], df[metric], color=ACCENT_CYAN, alpha=0.6, linewidth=1, label=f"Daily {metric.upper()}")

    # Plot rolling mean
    ax.plot(df["date"], df["rolling_mean"], color=ACCENT_GREEN, linewidth=2, label=f"{rolling_window}D Rolling Mean")

    # Plot confidence bands
    ax.fill_between(
        df["date"],
        df["lower_band"],
        df["upper_band"],
        color=ACCENT_GREEN,
        alpha=0.2,
        label="±1 Std Dev"
    )

    # Zero line
    ax.axhline(y=0, color=TEXT_SECONDARY, linestyle="--", linewidth=1, alpha=0.5)

    # Labels and title
    metric_name = "IC" if metric == "ic" else "Rank IC"
    ax.set_title(
        f"{result.factor_definition.name} - {metric_name} Time Series (Horizon={horizon})",
        fontsize=14,
        color=TEXT_PRIMARY,
        pad=20
    )
    ax.set_xlabel("Date", fontsize=11, color=TEXT_SECONDARY)
    ax.set_ylabel(metric_name, fontsize=11, color=TEXT_SECONDARY)

    # Legend
    ax.legend(loc="upper left", framealpha=0.9)

    # Tight layout
    fig.tight_layout()

    # Save if requested
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=150, facecolor=BACKGROUND, edgecolor="none")

    return fig


def _plot_layer_returns_heatmap_figure(
    result: FactorRunResult,
    horizon: int,
    *,
    output_path: Path | None = None,
    figsize: tuple[int, int] = (12, 8),
) -> Figure:
    """Plot quantile layer returns as a heatmap.

    Args:
        result: Factor evaluation result
        horizon: Horizon to plot
        output_path: Optional path to save figure
        figsize: Figure size in inches

    Returns:
        Matplotlib Figure object
    """
    _setup_dark_style()

    # Extract layer records
    layer_records = [r for r in result.layer_records if r.get("horizon") == horizon]

    if not layer_records:
        raise ValueError(f"No layer records found for horizon {horizon}")

    # Build data matrix: rows = dates, columns = layers
    dates_set = sorted(set(r["trade_date"] for r in layer_records))
    layers_set = sorted(
        {
            r.get("layer", r.get("quantile"))
            for r in layer_records
            if r.get("layer", r.get("quantile")) is not None
        }
    )
    if not layers_set:
        raise ValueError(f"Layer records have no layer/quantile field for horizon {horizon}")

    # Create matrix
    matrix = np.full((len(dates_set), len(layers_set)), np.nan)
    date_to_idx = {d: i for i, d in enumerate(dates_set)}
    layer_to_idx = {q: i for i, q in enumerate(layers_set)}

    for record in layer_records:
        i = date_to_idx[record["trade_date"]]
        layer = record.get("layer", record.get("quantile"))
        if layer not in layer_to_idx:
            continue
        j = layer_to_idx[layer]
        matrix[i, j] = record.get(
            "equal_weight_return",
            record.get("forward_return", record.get("mean_return", np.nan)),
        )

    finite = matrix[np.isfinite(matrix)]
    scale = float(np.nanpercentile(np.abs(finite), 95)) if len(finite) else 1.0
    scale = max(scale, 1e-12)

    # Create figure
    fig, ax = plt.subplots(figsize=figsize)

    # Plot heatmap
    im = ax.imshow(
        matrix,
        aspect="auto",
        cmap="RdYlGn",
        interpolation="nearest",
        vmin=-scale,
        vmax=scale,
    )

    # Colorbar
    cbar = fig.colorbar(im, ax=ax, pad=0.02)
    cbar.set_label("Forward Return", rotation=270, labelpad=20, color=TEXT_PRIMARY)
    cbar.ax.yaxis.set_tick_params(color=TEXT_SECONDARY)

    # Labels
    ax.set_xticks(range(len(layers_set)))
    ax.set_xticklabels([f"Q{q}" for q in layers_set])
    ax.set_xlabel("Quantile Layer", fontsize=11, color=TEXT_SECONDARY)

    # Show every Nth date to avoid crowding
    step = max(1, len(dates_set) // 20)
    ax.set_yticks(range(0, len(dates_set), step))
    ax.set_yticklabels([dates_set[i] for i in range(0, len(dates_set), step)], fontsize=8)
    ax.set_ylabel("Trade Date", fontsize=11, color=TEXT_SECONDARY)

    # Title
    ax.set_title(
        f"{result.factor_definition.name} - Layer Returns Heatmap (Horizon={horizon})",
        fontsize=14,
        color=TEXT_PRIMARY,
        pad=20
    )

    # Tight layout
    fig.tight_layout()

    # Save if requested
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=150, facecolor=BACKGROUND, edgecolor="none")

    return fig


def _plot_factor_correlation_matrix_figure(
    results: list[FactorRunResult],
    horizon: int,
    *,
    metric: Literal["ic", "rank_ic"] = "rank_ic",
    output_path: Path | None = None,
    figsize: tuple[int, int] = (10, 8),
) -> Figure:
    """Plot correlation matrix between multiple factors.

    Args:
        results: List of factor evaluation results
        horizon: Horizon to analyze
        metric: Which IC metric to use for correlation
        output_path: Optional path to save figure
        figsize: Figure size in inches

    Returns:
        Matplotlib Figure object
    """
    _setup_dark_style()

    if len(results) < 2:
        raise ValueError("Need at least 2 factors to compute correlation")

    # Extract IC series for each factor
    factor_series = {}

    for result in results:
        daily_records = [r for r in result.daily_records if r.get("horizon") == horizon]

        if not daily_records:
            continue

        dates = [r["trade_date"] for r in daily_records]
        ic_values = [r[metric] for r in daily_records]

        df = pd.DataFrame({"date": dates, metric: ic_values})
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")

        factor_series[result.factor_definition.name] = df[metric]

    if len(factor_series) < 2:
        raise ValueError(f"Insufficient factors with data at horizon {horizon}")

    # Build correlation matrix
    df_combined = pd.DataFrame(factor_series)
    corr_matrix = df_combined.corr()

    # Create figure
    fig, ax = plt.subplots(figsize=figsize)

    # Plot heatmap
    im = ax.imshow(corr_matrix, aspect="auto", cmap="RdBu_r", vmin=-1, vmax=1, interpolation="nearest")

    # Colorbar
    cbar = fig.colorbar(im, ax=ax, pad=0.02)
    cbar.set_label("Correlation", rotation=270, labelpad=20, color=TEXT_PRIMARY)
    cbar.ax.yaxis.set_tick_params(color=TEXT_SECONDARY)

    # Labels
    factor_names = corr_matrix.columns.tolist()
    ax.set_xticks(range(len(factor_names)))
    ax.set_xticklabels(factor_names, rotation=45, ha="right")
    ax.set_yticks(range(len(factor_names)))
    ax.set_yticklabels(factor_names)

    # Annotate with correlation values
    for i in range(len(factor_names)):
        for j in range(len(factor_names)):
            ax.text(
                j, i, f"{corr_matrix.iloc[i, j]:.2f}",
                ha="center", va="center",
                color=TEXT_PRIMARY if abs(corr_matrix.iloc[i, j]) < 0.5 else BACKGROUND,
                fontsize=9
            )

    # Title
    metric_name = "IC" if metric == "ic" else "Rank IC"
    ax.set_title(
        f"Factor {metric_name} Correlation Matrix (Horizon={horizon})",
        fontsize=14,
        color=TEXT_PRIMARY,
        pad=20
    )

    # Tight layout
    fig.tight_layout()

    # Save if requested
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=150, facecolor=BACKGROUND, edgecolor="none")

    return fig


def plot_ic_time_series(
    result: FactorRunResult,
    horizon: int,
    *,
    metric: Literal["ic", "rank_ic"] = "rank_ic",
    rolling_window: int = 20,
    output_path: Path | None = None,
    figsize: tuple[int, int] = (12, 6),
) -> dict[str, Any]:
    """Return an IC time-series plot as a structured HTML result."""
    return _render_result(
        lambda: _plot_ic_time_series_figure(
            result,
            horizon,
            metric=metric,
            rolling_window=rolling_window,
            output_path=None,
            figsize=figsize,
        ),
        output_path=output_path,
        title=f"{result.factor_definition.name} - IC Time Series (Horizon={horizon})",
    )


def plot_layer_returns_heatmap(
    result: FactorRunResult,
    horizon: int,
    *,
    output_path: Path | None = None,
    figsize: tuple[int, int] = (12, 8),
) -> dict[str, Any]:
    """Return quantile-layer returns as a structured HTML result."""
    return _render_result(
        lambda: _plot_layer_returns_heatmap_figure(
            result,
            horizon,
            output_path=None,
            figsize=figsize,
        ),
        output_path=output_path,
        title=f"{result.factor_definition.name} - Layer Returns Heatmap (Horizon={horizon})",
    )


def plot_factor_correlation_matrix(
    results: list[FactorRunResult],
    horizon: int,
    *,
    metric: Literal["ic", "rank_ic"] = "rank_ic",
    output_path: Path | None = None,
    figsize: tuple[int, int] = (10, 8),
) -> dict[str, Any]:
    """Return factor correlation analysis as a structured HTML result."""
    return _render_result(
        lambda: _plot_factor_correlation_matrix_figure(
            results,
            horizon,
            metric=metric,
            output_path=None,
            figsize=figsize,
        ),
        output_path=output_path,
        title=f"Factor Correlation Matrix (Horizon={horizon})",
    )


def plot_factor_comparison(
    results: list[FactorRunResult],
    *,
    metric: Literal["mean_ic", "mean_rank_ic", "ic_ir", "rank_ic_ir", "mean_long_short"] = "mean_ic",
    horizon: int = 1,
    output_path: Path | None = None,
    figsize: tuple[int, int] = (10, 6),
) -> dict[str, Any]:
    """Compare one aggregate metric across factors."""
    def build() -> Figure:
        if not results:
            raise ValueError("At least one factor is required")
        names: list[str] = []
        values: list[float] = []
        for item in results:
            factor_metric = next((row for row in item.metrics if row.horizon == horizon), None)
            if factor_metric is None:
                raise ValueError(
                    f"No metrics found for factor {item.factor_definition.name} at horizon {horizon}"
                )
            value = getattr(factor_metric, metric)
            if value is None:
                raise ValueError(
                    f"Metric {metric} is unavailable for factor {item.factor_definition.name}"
                )
            names.append(item.factor_definition.name)
            values.append(float(value))

        _setup_dark_style()
        figure, axis = plt.subplots(figsize=figsize)
        axis.bar(names, values, color=ACCENT_CYAN)
        axis.set_title(f"Factor Comparison: {metric} (Horizon={horizon})", color=TEXT_PRIMARY)
        axis.set_ylabel(metric, color=TEXT_SECONDARY)
        axis.tick_params(axis="x", labelrotation=30)
        figure.tight_layout()
        return figure

    return _render_result(
        build,
        output_path=output_path,
        title=f"Factor Comparison: {metric} (Horizon={horizon})",
    )


def create_factor_dashboard(
    result: FactorRunResult,
    *,
    output_dir: Path,
    horizon: int | None = None,
) -> dict[str, Any]:
    """Write the standard factor plots and an index page."""
    output_dir = Path(output_dir)
    selected_horizon = horizon
    if selected_horizon is None:
        selected_horizon = result.metrics[0].horizon if result.metrics else 1
    output_dir.mkdir(parents=True, exist_ok=True)
    ic_path = output_dir / "ic_time_series.html"
    layer_path = output_dir / "layer_returns_heatmap.html"
    ic_result = plot_ic_time_series(result, selected_horizon, output_path=ic_path)
    layer_result = plot_layer_returns_heatmap(result, selected_horizon, output_path=layer_path)
    if ic_result["status"] != "success":
        return ic_result
    if layer_result["status"] != "success":
        return layer_result
    index_html = (
        "<!doctype html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(result.factor_definition.name)} dashboard</title></head>\n"
        f"<body style=\"background:{BACKGROUND};color:{TEXT_PRIMARY};\">"
        f"<h1>{escape(result.factor_definition.name)} dashboard</h1>"
        '<ul><li><a href="ic_time_series.html">IC Time Series</a></li>'
        '<li><a href="layer_returns_heatmap.html">Layer Returns Heatmap</a></li></ul>'
        "</body></html>\n"
    )
    index_path = output_dir / "index.html"
    index_path.write_text(index_html, encoding="utf-8")
    return {
        "status": "success",
        "output_dir": str(output_dir),
        "index_path": str(index_path),
        "plots": [str(ic_path), str(layer_path)],
    }


__all__ = [
    "create_factor_dashboard",
    "plot_factor_comparison",
    "plot_factor_correlation_matrix",
    "plot_ic_time_series",
    "plot_layer_returns_heatmap",
]
