from __future__ import annotations

import configparser
from pathlib import Path

import pytest

import web.library as library
from web.server import app


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
@pytest.mark.parametrize(
    "strategy_name",
    (
        "bulk_0316_rsi_reclaim",
        "codex_2024_2025_shock_reclaim_confirm",
        "codex_2024_2026_qualified_reclaim_chase",
        "codex_2024_now_ret400_win55_2x2",
        "codex_chase_dd_control_breakout",
        "codex_chase_momentum_breakout",
        "codex_net_mf_amount_pulse",
        "codex_post_burst_quiet_reclaim",
    ),
)
def test_selected_library_strategies_use_slot_broker(strategy_name: str):
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(library.LIBRARY_ROOT / strategy_name / "config.ini"), encoding="utf-8")

    assert parser.get("portfolio", "engine") == "slot_broker"


def test_admin_control_surface_is_not_registered():
    routes = {rule.rule for rule in app.url_map.iter_rules()}

    assert "/admin" not in routes
    assert not any(route.startswith("/api/admin/") for route in routes)


def test_product_ui_registers_compare_without_admin():
    app_source = (ROOT / "web" / "frontend" / "src" / "App.vue").read_text(encoding="utf-8")

    assert "StrategyComparePage" in app_source
    assert "kind: 'compare'" in app_source
    assert "AdminPage" not in app_source
