from __future__ import annotations

import importlib
import sys
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue.plot import configure_plotly_renderer, show_plotly_figure


def test_configure_plotly_renderer_defaults_to_browser(monkeypatch):
    import plotly.io as pio

    previous = pio.renderers.default
    monkeypatch.delenv("PLOTLY_RENDERER", raising=False)
    try:
        pio.renderers.default = "json"
        renderer = configure_plotly_renderer()
        assert renderer == "browser"
        assert pio.renderers.default == "browser"
    finally:
        pio.renderers.default = previous


def test_configure_plotly_renderer_respects_env_override(monkeypatch):
    import plotly.io as pio

    previous = pio.renderers.default
    monkeypatch.setenv("PLOTLY_RENDERER", "svg")
    try:
        pio.renderers.default = "json"
        renderer = configure_plotly_renderer()
        assert renderer == "svg"
        assert pio.renderers.default == "svg"
    finally:
        pio.renderers.default = previous


def test_backtest_package_does_not_configure_plotly_renderer_on_import(monkeypatch):
    monkeypatch.delitem(sys.modules, "backtest", raising=False)
    with patch("backtest.netvalue.plot.configure_plotly_renderer") as mocked:
        module = importlib.import_module("backtest")
    assert module is not None
    mocked.assert_not_called()


def test_show_plotly_figure_configures_renderer_before_show():
    fig = Mock()
    with patch("backtest.netvalue.plot.configure_plotly_renderer", return_value="browser") as mocked:
        renderer = show_plotly_figure(fig)
    assert renderer == "browser"
    mocked.assert_called_once_with("browser")
    fig.show.assert_called_once_with()


def test_show_plotly_figure_swallows_show_errors():
    fig = Mock()
    fig.show.side_effect = RuntimeError("no browser")

    with patch("backtest.netvalue.plot.configure_plotly_renderer", return_value="browser") as mocked:
        renderer = show_plotly_figure(fig)

    assert renderer == "browser"
    mocked.assert_called_once_with("browser")
    fig.show.assert_called_once_with()


def test_show_plotly_figure_skips_display_when_headless(monkeypatch):
    fig = Mock()
    monkeypatch.setenv("PLOTLY_SHOW", "0")

    with patch("backtest.netvalue.plot.configure_plotly_renderer", return_value="json") as mocked:
        renderer = show_plotly_figure(fig)

    assert renderer == "json"
    mocked.assert_called_once_with("browser")
    fig.show.assert_not_called()
