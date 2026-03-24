"""
Plotly renderer configuration helpers.
"""
from __future__ import annotations

import os
from typing import Any

DEFAULT_PLOTLY_RENDERER = "browser"


def configure_plotly_renderer(default_renderer: str = DEFAULT_PLOTLY_RENDERER) -> str | None:
    try:
        import plotly.io as pio
    except Exception:
        return None

    env_renderer = os.environ.get("PLOTLY_RENDERER", "").strip()
    renderer = env_renderer or default_renderer
    if pio.renderers.default != renderer:
        pio.renderers.default = renderer
    return renderer


def show_plotly_figure(fig: Any, default_renderer: str = DEFAULT_PLOTLY_RENDERER) -> str | None:
    renderer = configure_plotly_renderer(default_renderer)
    try:
        fig.show()
    except Exception:
        return renderer
    return renderer


__all__ = ["DEFAULT_PLOTLY_RENDERER", "configure_plotly_renderer", "show_plotly_figure"]
