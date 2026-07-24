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
        "codex_post_burst_quiet_reclaim",
    ),
)
def test_selected_library_strategies_use_slot_broker(strategy_name: str):
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(library.LIBRARY_ROOT / strategy_name / "config.ini"), encoding="utf-8")

    assert parser.get("portfolio", "engine") == "slot_broker"


def test_deleted_strategies_are_absent_from_product_library():
    deleted = {"bulk_0212_rsi_reclaim", "codex_net_mf_amount_pulse"}
    catalog_names = {item["name"] for item in library.get_library_catalog()["items"]}

    assert deleted.isdisjoint(catalog_names)


def test_maintenance_control_surface_is_registered():
    routes = {rule.rule for rule in app.url_map.iter_rules()}

    assert "/admin" in routes
    assert "/api/admin/data-update/run" in routes
    assert "/api/admin/version-update/run" in routes
    assert "/api/admin/strategies/upload" in routes
    assert "/api/admin/strategies/<name>" in routes


def test_product_ui_registers_compare_and_maintenance():
    app_source = (ROOT / "web" / "frontend" / "src" / "App.vue").read_text(encoding="utf-8")

    assert "StrategyComparePage" in app_source
    assert "kind: 'compare'" in app_source
    assert "AdminPage" in app_source
    assert "kind: 'admin'" in app_source


def test_admin_api_requires_configured_token(monkeypatch):
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "test-secret")
    client = app.test_client()

    unauthorized = client.get("/api/admin/status")

    assert unauthorized.status_code == 401
    assert unauthorized.get_json()["error"] == "admin_auth_required"
