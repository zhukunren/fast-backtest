from __future__ import annotations

import json
import sys
from pathlib import Path

import web.library as library
import web.server as server_module
from tests_support.web_cache import publish_web_cache_fixture
from web.server import app


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_default_library_root_is_inside_web_subsystem():
    assert library.LIBRARY_ROOT == ROOT / "web" / "strategy_library"


def _write_strategy_module(module_path: Path, body: str) -> None:
    module_path.parent.mkdir(parents=True, exist_ok=True)
    module_path.write_text(body, encoding="utf-8")


def _write_library_strategy(
    root: Path,
    *,
    name: str,
    module: str,
    title: str,
    summary: str,
    strategy_body: str,
    cached_meta: dict | None = None,
) -> None:
    strategy_dir = root / name
    strategy_dir.mkdir(parents=True, exist_ok=True)
    config_text = f"""# 策略: {title}
#
# 说明: {summary}

[strategy]
module = {module}

[backtest]
start_time = 20240101
end_time = 20241231
offset_days = 120
universe_prefixes = 300,301
exclude_bj = 1
exclude_st = 1
"""
    (strategy_dir / "config.ini").write_text(config_text, encoding="utf-8")
    (strategy_dir / "strategy.py").write_text(strategy_body.strip() + "\n", encoding="utf-8")

    if cached_meta is not None:
        cache_dir = strategy_dir / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "meta.json").write_text(
            json.dumps(cached_meta, ensure_ascii=False),
            encoding="utf-8",
        )
        final_net_value = cached_meta.get("result", {}).get("final_net_value", 1.0)
        (cache_dir / "net_value.json").write_text(
            json.dumps(
                {
                    "dates": ["2024-01-02"],
                    "net_value": [final_net_value],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        publish_web_cache_fixture(
            strategy_dir,
            flat_cache_dir=cache_dir,
            generation_id=str(cached_meta.get("run_id") or "fixture-run"),
        )


def test_library_catalog_and_api_return_structured_catalog(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    library_root = project_root / "web" / "strategy_library"

    alpha_body = """
class Strategy:
    STRATEGY_META = {
        "top_n": 8,
        "sort_spec": ["-score"],
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
    }
"""
    beta_body = """
STRATEGY_META = {
    "top_n": 12,
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "portfolio_num_j": 6,
    "portfolio_num_i": 2,
}
"""

    _write_library_strategy(
        library_root,
        name="demo_alpha",
        module="strategy.py",
        title="demo_alpha",
        summary="内置候选，已有缓存",
        strategy_body=alpha_body,
        cached_meta={
            "run_id": "20260314_220000_00001",
            "timestamp": "2026-03-14T22:00:00",
            "duration_sec": 6.5,
            "strategy_module": "strategy.py",
            "backtest": {
                "start_time": "20240101",
                "end_time": "20241231",
                "offset_days": 120,
                "universe_prefixes": ["300", "301"],
                "exclude_bj": True,
                "exclude_st": True,
            },
            "extra": {"status": "completed"},
            "strategy_meta": {
                "top_n": 8,
                "sort_spec": [["score", False]],
                "portfolio_num_j": 4,
                "portfolio_num_i": 2,
            },
            "result": {
                "cum_return": 0.32,
                "max_drawdown": 0.11,
                "final_net_value": 1.32,
                "actual_segment_trade_count": 42,
                "actual_segment_avg_trade_return": 0.013,
                "actual_segment_win_rate": 0.57,
            },
            "sparkline": [1.0, 1.08, 1.18, 1.32],
        },
    )
    _write_library_strategy(
        library_root,
        name="demo_beta",
        module="strategy.py",
        title="Demo Beta",
        summary="候选函数，等待回测",
        strategy_body=beta_body,
        cached_meta=None,
    )

    monkeypatch.setattr(library, "_project_root", project_root)
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    frontend_dist = tmp_path / "frontend_dist"
    frontend_manifest = frontend_dist / ".vite" / "manifest.json"
    frontend_manifest.parent.mkdir(parents=True, exist_ok=True)
    frontend_manifest.write_text(
        json.dumps(
            {
                "src/main.ts": {
                    "file": "assets/app.js",
                    "css": ["assets/app.css"],
                    "isEntry": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(server_module, "_frontend_dist_root", frontend_dist)

    catalog = library.get_library_catalog()
    assert sorted(catalog.keys()) == ["filters", "items", "overview"]
    assert catalog["overview"]["total"] == 2
    assert catalog["overview"]["cached"] == 1
    assert catalog["overview"]["completed"] == 1
    assert catalog["overview"]["positive"] == 1

    items = catalog["items"]
    assert [item["name"] for item in items] == ["demo_alpha", "demo_beta"]
    assert items[0]["family"] == "library"
    assert items[0]["status"] == "completed"
    assert items[0]["start_time"] == "20240101"
    assert items[0]["end_time"] == "20241231"
    assert items[0]["summary"] == "买入条件：按策略评分排序后买入前 8 名候选股；卖出条件：出现策略卖出信号后调仓离场；仓位：4*2；风格：综合选股型"
    assert items[0]["buy_logic"] == "按策略评分排序后买入前 8 名候选股"
    assert items[0]["sell_logic"] == "出现策略卖出信号后调仓离场"
    assert items[0]["position_text"] == "4*2"
    assert items[0]["style_label"] == "综合选股型"
    assert items[0]["portfolio_label"] == "4x2"
    assert items[0]["local_source_file"] == "strategy.py"
    assert items[0]["strategy_version"].startswith("v-")
    assert items[0]["version_status"] == "verified"
    assert items[0]["version_status_label"] == "已验证"
    assert len(items[0]["source_hash"]) == 12
    assert len(items[0]["config_hash"]) == 12
    assert items[0]["run_id"] == "20260314_220000_00001"
    assert items[0]["rank"] == 1
    assert items[0]["sparkline"] == [1.0, 1.08, 1.18, 1.32]
    assert items[1]["family"] == "library"
    assert items[1]["status"] == "idle"
    assert items[1]["start_time"] == "20240101"
    assert items[1]["end_time"] == "20241231"
    assert items[1]["title"] == "Demo Beta"
    assert items[1]["summary"] == "买入条件：按策略评分排序后买入前 12 名候选股；卖出条件：出现策略卖出信号后调仓离场；仓位：6*2；风格：综合选股型"
    assert items[1]["buy_logic"] == "按策略评分排序后买入前 12 名候选股"
    assert items[1]["sell_logic"] == "出现策略卖出信号后调仓离场"
    assert items[1]["position_text"] == "6*2"
    assert items[1]["style_label"] == "综合选股型"
    assert items[1]["local_source_file"] == "strategy.py"
    assert items[1]["strategy_version"].startswith("v-")
    assert items[1]["version_status"] == "current"
    assert items[1]["version_status_label"] == "当前版本"
    assert len(items[1]["source_hash"]) == 12
    assert len(items[1]["config_hash"]) == 12

    assert (library_root / "demo_alpha" / "strategy.py").read_text(encoding="utf-8").strip().startswith("class Strategy:")
    assert (library_root / "demo_beta" / "strategy.py").read_text(encoding="utf-8").strip().startswith("STRATEGY_META = {")

    families = {item["value"] for item in catalog["filters"]["families"]}
    statuses = {item["value"] for item in catalog["filters"]["statuses"]}
    assert {"all", "library"} <= families
    assert {"all", "completed", "idle"} <= statuses

    with app.test_client() as client:
        response = client.get("/api/library")
        assert response.status_code == 200
        payload = response.get_json()
        assert payload["items"][0]["sparkline"] == [1.0, 1.08, 1.18, 1.32]
        assert payload["items"][0]["version_status"] == "verified"

        index_page = client.get("/")
        assert index_page.status_code == 200
        index_html = index_page.get_data(as_text=True)
        assert 'id="app"' in index_html
        assert "/__frontend/" in index_html
        legacy_page = client.get("/?legacy=1")
        assert legacy_page.status_code == 200
        legacy_html = legacy_page.get_data(as_text=True)
        assert 'id="backtest-selected-btn"' in legacy_html
        assert 'id="backtest-all-btn"' in legacy_html
        assert "await globalThis.load();" in legacy_html
        assert "function renderNetValueChart(entry, nvData)" not in legacy_html
        assert "async function load()" not in legacy_html
        assert ".trade-tag.shares-scaled" in legacy_html
        assert ".holding-shares-inline" in legacy_html
        assert ".holding-stock-list" in legacy_html
        assert ".holding-stock-inline" in legacy_html
        assert ".trade-tag.pnl-profit" in legacy_html
        assert ".trade-tag.pnl-loss" in legacy_html
        assert ".holdings-summary-grid.compact" in legacy_html
        assert ".card-actions .card-primary-btn {" in legacy_html
        assert ".card-actions .card-secondary-btn {" in legacy_html
        assert 'font-family: "Consolas", "SFMono-Regular", "Roboto Mono", monospace;' in legacy_html
        assert ".backtest-panel-head .metric-label {" in legacy_html
        assert ".status-pill.status-completed,\n.status-pill.status-cached {" in legacy_html
        assert ".status-pill.status-idle,\n.status-pill.status-cached {" not in legacy_html
        static_js = client.get("/static/library.js")
        assert static_js.status_code == 200
        static_text = static_js.get_data(as_text=True)
        assert "function formatChartTooltipValue(value)" in static_text
        assert "${esc(item.position_text || '-')}" not in static_text
        assert "${esc(item.style_label || '-')}" not in static_text
        assert "${esc(entry.position_text || '-')}" not in static_text
        assert "${esc(entry.style_label || '-')}" not in static_text
        assert "buildLogicRows(entry)" not in static_text
        assert 'id="trade-filter-controls"' in static_text
        assert "function renderTradeFilterButtons(view)" in static_text
        assert "['risk', '风控']" in static_text
        assert "function setTradeFilter(value)" in static_text
        dispose_chart_block = static_text.split("function disposeChart() {", 1)[1].split("function closeDetail()", 1)[0]
        assert "currentTradesData = null;" not in dispose_chart_block
        assert "valueFormatter: formatChartTooltipValue" in static_text
        assert "alwaysShowContent: true" in static_text
        assert "type: 'showTip'" in static_text
        assert "const payloadResults = await Promise.allSettled" in static_text
        assert "const [nvResult, tradesResult, holdingsResult] = await Promise.allSettled" in static_text
        assert "/holdings`)" in static_text
        assert "async function fetchHoldingsPayload(name)" in static_text
        assert "每日持仓缓存缺失或无效，请重新回测该策略以生成新版持仓缓存。" in static_text
        assert "function renderDailyHoldings(holdingsData)" in static_text
        assert 'onclick="shiftHoldingsFocus(-1)">上一日</button>' in static_text
        assert 'id="holdings-wrap"' in static_text
        assert 'id="holdings-mode-controls"' in static_text
        assert 'id="holdings-date-select"' in static_text
        assert 'id="holdings-summary-grid"' in static_text
        assert 'id="holdings-trade-summary-grid"' in static_text
        assert 'id="holdings-trade-summary-wrap"' in static_text
        assert 'id="holdings-current-view-controls"' in static_text
        assert 'id="holdings-history-wrap"' in static_text
        assert 'id="holdings-search-input"' in static_text
        assert "function renderHoldingsSummary(summary, dateKey)" in static_text
        assert "function renderHoldingsTradeSummary(dateKey)" in static_text
        assert "function normalizeHoldingsTradeDirection(direction, source = '')" in static_text
        assert "function holdingsTradeDirectionLabel(row)" in static_text
        assert "function setHoldingsCurrentView(value)" in static_text
        assert "function renderHoldingSharesCell(row)" in static_text
        assert "function renderHoldingPnlBadge(value)" in static_text
        assert "function aggregationPositionRatio(row)" in static_text
        assert "function estimateHoldingQuantity(row)" in static_text
        assert "function normalizeHoldingRowsForAggregation(rows)" in static_text
        assert "function renderHoldingStockCell(row)" in static_text
        assert "function renderHoldingStockListCell(row)" in static_text
        assert "function setHoldingsDisplayMode(value)" in static_text
        assert "globalThis.setHoldingsDisplayMode = setHoldingsDisplayMode;" in static_text
        assert "function holdingSharesNoteText(row)" in static_text
        assert "holdingSharesScaled(row)" in static_text
        assert "trade-tag shares-scaled" in static_text
        assert "盈利 ${formatSignedHoldingValue(num, 2)}" in static_text
        assert "亏损 ${formatSignedHoldingValue(num, 2)}" in static_text
        assert "卖出（风控减仓）" in static_text
        assert "买入（风控加仓）" in static_text
        assert "普通模式" in static_text
        assert "专业模式" in static_text
        assert "holdingsCurrentView = 'stock';" in static_text
        assert "holdingsDisplayMode = 'simple';" in static_text
        assert "row.__agg_position_ratio = slotRatio * holdingValue / totalHoldingValue;" in static_text
        assert "cost_price: group.hasCostValue && group.costQty > 1e-9 ? roundHoldingNumber(group.costValue / group.costQty, 4) : null," in static_text
        assert "function resolveInitialHoldingsFocusDate(holdingsData = currentDailyHoldings)" in static_text
        assert "realized_pnl" in static_text
        assert "unrealized_pnl" in static_text
        assert "成本价" in static_text
        assert "有效股数" in static_text
        assert "原始股数" in static_text
        assert "风控缩放" in static_text
        assert "已卖出收益" in static_text
        assert "今日交易" in static_text
        assert "当日交易记录" in static_text
        assert "风控/调仓" in static_text
        assert "按股票汇总" in static_text
        assert "按槽位汇总" in static_text
        assert "return summary && typeof summary === 'object' ? summary : null;" in static_text
        assert "function setHoldingsFocusDate(value)" in static_text
        assert "function renderHoldingsHistory()" in static_text
        assert "const statusMessage = currentDailyHoldingsStatusMessage || '当前策略还没有可展示的按日持仓历史表。';" in static_text
        assert "function exportFocusedHoldings(format)" in static_text
        assert "onclick=\"exportFocusedHoldings('csv')\">导出CSV</button>" in static_text
        assert "onclick=\"exportFocusedHoldings('xls')\">导出Excel</button>" in static_text
        assert "const BACKTEST_WINDOW_STORAGE_KEY = 'strategy-library-backtest-window';" in static_text
        assert "function updateBacktestDate(event, name, field)" in static_text
        assert "function collectDateOverrides(names)" in static_text
        assert 'class="backtest-panel"' in static_text
        assert 'class="ghost-btn card-primary-btn"' in static_text
        assert 'class="compare-toggle card-secondary-btn ${isSelected ? \'active\' : \'\'}"' in static_text
        assert "回测区间" in static_text
        assert 'type="date"' in static_text
        assert "date_overrides," in static_text
        assert "globalThis.updateBacktestDate = updateBacktestDate;" in static_text
        assert 'oninput="updateHoldingsSearch(this.value)"' in static_text
        assert 'onchange="setHoldingsSlotFilter(this.value)"' in static_text
        assert 'onchange="setHoldingsDirectionFilter(this.value)"' in static_text
        assert "function resolveNonEmptyHoldingsDateList(holdingsData = currentDailyHoldings)" in static_text
        assert "tradeSection.hidden = simple;" not in static_text
        assert "pct(entry.cum_return || 0)" not in static_text
        assert 'onclick="clearSelection()">取消框选</button>' in static_text
        assert 'data-range-value="20" onclick="setDetailRange(20)">近20日</button>' in static_text
        assert 'data-range-value="10" onclick="setDetailRange(10)">近10日</button>' not in static_text
        assert "function resolveDetailAxisRange(value)" in static_text
        assert "Math.min(...slice) - 0.1" in static_text
        assert "Math.max(...slice) + 0.1" in static_text
        assert "return normalized === 20 || normalized === 60;" in static_text
        assert "detailRangeValue = 'all';" in static_text
        assert "detailRangeValue = currentChartData.dates.length > 20 ? 20 : 'all';" not in static_text
        assert "const currentRows = getDailyHoldingsRowsForDate(currentDate);" in static_text
        assert "if (currentRows.length) return currentDate;" in static_text
        assert "const nonEmptyDates = resolveNonEmptyHoldingsDateList(holdingsData);" in static_text
        assert "const fallbackDate = nonEmptyDates.filter(dateKey => dateKey <= currentDate).pop();" in static_text
        assert "return fallbackDate || nonEmptyDates[nonEmptyDates.length - 1];" in static_text
        assert "const fallbackIndex = focusDataIndex >= 0 ? focusDataIndex : currentChartData.dates.length - 1;" in static_text
        assert "focusDataIndex = safeIndex;" in static_text
        assert "syncDailyHoldingsToIndex(safeIndex);" in static_text
        assert 'id="crosshair-stats"' not in static_text
        assert "resetSelectionState();" in static_text
        assert "if (activeSelection) {" in static_text
        assert "series.push(...buildTradeMarkerSeries(tradesData));" not in static_text
        assert "attachTradeMarkerHandlers();" not in static_text
        assert static_text.index('<h3>每日持仓回看</h3>') < static_text.index('<h3>账单记录</h3>')
        assert static_text.index('<h4>当日持仓</h4>') < static_text.index('<h4>当日交易记录</h4>')
        detail_page = client.get("/strategy/demo_alpha?legacy=1")
        assert detail_page.status_code == 200
        assert 'id="detail-view"' in detail_page.get_data(as_text=True)
        compare_page = client.get("/compare?legacy=1")
        assert compare_page.status_code == 200
        assert 'id="compare-view"' in compare_page.get_data(as_text=True)

    assert payload["overview"]["total"] == 2
    assert payload["items"][0]["name"] == "demo_alpha"


def test_catalog_and_detail_normalize_legacy_negative_drawdown(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    _write_library_strategy(
        library_root,
        name="legacy_drawdown",
        module="strategy.py",
        title="Legacy Drawdown",
        summary="legacy cache",
        strategy_body="STRATEGY_META = {}",
        cached_meta={
            "run_id": "20260314_220000_00002",
            "strategy_module": "strategy.py",
            "backtest": {
                "start_time": "20240101",
                "end_time": "20241231",
                "offset_days": 120,
                "universe_prefixes": ["300", "301"],
                "exclude_bj": True,
                "exclude_st": True,
            },
            "extra": {"status": "completed"},
            "result": {
                "cum_return": 0.2,
                "max_drawdown": -0.12,
                "final_net_value": 1.2,
            },
        },
    )
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    entry = library.get_library_catalog()["items"][0]
    detail = library.get_library_detail("legacy_drawdown")

    assert entry["max_drawdown"] == 0.12
    assert detail is not None
    assert detail["result"]["max_drawdown"] == 0.12


def test_catalog_metrics_follow_net_value_curve_baseline(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    _write_library_strategy(
        library_root,
        name="curve_metrics",
        module="strategy.py",
        title="Curve Metrics",
        summary="curve cache",
        strategy_body="STRATEGY_META = {}",
        cached_meta={
            "run_id": "20260314_220000_00003",
            "strategy_module": "strategy.py",
            "backtest": {
                "start_time": "20240101",
                "end_time": "20241231",
                "offset_days": 120,
                "universe_prefixes": ["300", "301"],
                "exclude_bj": True,
                "exclude_st": True,
            },
            "extra": {"status": "completed"},
            "result": {
                "cum_return": 0.2,
                "max_drawdown": -0.12,
                "final_net_value": 1.2,
            },
        },
    )
    strategy_dir = library_root / "curve_metrics"
    cache_dir = strategy_dir / "cache"
    (cache_dir / "net_value.json").write_text(
        json.dumps({
            "dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "net_value": [0.99, 1.01, 0.98],
        }),
        encoding="utf-8",
    )
    publish_web_cache_fixture(
        strategy_dir,
        flat_cache_dir=cache_dir,
        generation_id="20260314_220000_00004",
    )
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    entry = library.get_library_catalog()["items"][0]
    detail = library.get_library_detail("curve_metrics")

    assert entry["cum_return"] == -0.02
    assert entry["final_net_value"] == 0.98
    assert entry["max_drawdown"] == 0.029703
    assert detail is not None
    assert detail["result"]["cum_return"] == -0.02
    assert detail["result"]["final_net_value"] == 0.98
    assert detail["result"]["max_drawdown"] == 0.029703


def test_index_prefers_vue_template_when_manifest_exists(tmp_path, monkeypatch):
    dist_root = tmp_path / "frontend_dist"
    (dist_root / "favicon.svg").parent.mkdir(parents=True, exist_ok=True)
    (dist_root / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    manifest_path = dist_root / ".vite" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "src/main.ts": {
                    "file": "assets/app.js",
                    "css": ["assets/app.css"],
                    "isEntry": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(server_module, "_frontend_dist_root", dist_root)

    with app.test_client() as client:
        response = client.get("/")
        assert response.status_code == 200
        text = response.get_data(as_text=True)
        assert 'id="app"' in text
        assert 'href="/__frontend/favicon.svg"' in text
        assert "/__frontend/assets/app.js" in text
        assert "/__frontend/assets/app.css" in text
        favicon = client.get("/__frontend/favicon.svg")
        assert favicon.status_code == 200


def test_index_can_force_legacy_template_even_when_vue_manifest_exists(tmp_path, monkeypatch):
    dist_root = tmp_path / "frontend_dist"
    manifest_path = dist_root / ".vite" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "src/main.ts": {
                    "file": "assets/app.js",
                    "isEntry": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(server_module, "_frontend_dist_root", dist_root)

    with app.test_client() as client:
        response = client.get("/?legacy=1")
        assert response.status_code == 200
        text = response.get_data(as_text=True)
        assert 'id="app"' not in text
        assert 'id="compare-view"' in text


def test_frontend_visualization_panels_register_required_echarts_modules_and_payload_fallbacks():
    root = Path(__file__).resolve().parents[1]
    echarts_source = (root / "frontend" / "src" / "lib" / "echarts.ts").read_text(encoding="utf-8")
    detail_source = (root / "frontend" / "src" / "features" / "detail" / "StrategyDetailPage.vue").read_text(encoding="utf-8")
    compare_source = (root / "frontend" / "src" / "features" / "compare" / "StrategyComparePage.vue").read_text(encoding="utf-8")
    heatmap_source = (root / "frontend" / "src" / "components" / "HoldingsHeatmapPanel.vue").read_text(encoding="utf-8")
    net_value_source = (root / "frontend" / "src" / "components" / "NetValueChartPanel.vue").read_text(encoding="utf-8")
    library_types_source = (root / "frontend" / "src" / "types" / "library.ts").read_text(encoding="utf-8")
    distribution_source = (root / "frontend" / "src" / "components" / "TradeDistributionPanel.vue").read_text(encoding="utf-8")
    return_heatmap_source = (root / "frontend" / "src" / "components" / "ReturnHeatmapPanel.vue").read_text(encoding="utf-8")
    return_heatmap_chart_source = (root / "frontend" / "src" / "components" / "ReturnHeatmapChart.vue").read_text(encoding="utf-8")
    compare_return_heatmap_source = (root / "frontend" / "src" / "components" / "CompareReturnHeatmapPanel.vue").read_text(encoding="utf-8")
    return_heatmap_utils_source = (root / "frontend" / "src" / "utils" / "returnHeatmap.ts").read_text(encoding="utf-8")
    card_source = (root / "frontend" / "src" / "features" / "catalog" / "components" / "StrategyCard.vue").read_text(encoding="utf-8")
    catalog_page_source = (root / "frontend" / "src" / "features" / "catalog" / "StrategyLibraryPage.vue").read_text(encoding="utf-8")
    redesign_source = (root / "frontend" / "src" / "frontend-redesign.css").read_text(encoding="utf-8")
    server_source = (root / "server.py").read_text(encoding="utf-8")
    server_runtime_source = (root / "server_runtime.py").read_text(encoding="utf-8")

    assert "BarChart" in echarts_source
    assert "HeatmapChart" in echarts_source
    assert "CalendarComponent" in echarts_source
    assert "VisualMapComponent" in echarts_source
    assert "type: 'heatmap'" in heatmap_source
    assert "isWeekendDate" in heatmap_source
    assert "['周一', '周二', '周三', '周四', '周五']" in heatmap_source
    assert "position: 'top'" in heatmap_source
    assert "xAxisIndex: [0, 1]" in heatmap_source
    assert "markLine" in heatmap_source
    assert "yearBoundaryWeeks" in heatmap_source
    assert "type: 'bar'" in distribution_source
    assert "type: 'line'" in distribution_source
    assert "monthIndexToKey" in distribution_source
    assert "zeroTradeMonthLabels" in distribution_source
    assert "0 交易月份" in distribution_source
    assert "interval: viewMode.value === 'month' ? 0 : 'auto'" in distribution_source
    assert "ReturnHeatmapChart" in return_heatmap_source
    assert "buildReturnHeatmapData" in return_heatmap_source
    assert "hasReturnHeatmapExcessSeries" in return_heatmap_source
    assert "DEFAULT_RETURN_HEATMAP_GRANULARITY" in return_heatmap_source
    assert "DEFAULT_RETURN_HEATMAP_METRIC_MODE" in return_heatmap_source
    assert "RETURN_HEATMAP_GRANULARITY_OPTIONS" in return_heatmap_source
    assert "RETURN_HEATMAP_METRIC_OPTIONS" in return_heatmap_source
    assert "type: 'heatmap'" in return_heatmap_chart_source
    assert "dimension: 2" in return_heatmap_chart_source
    assert "#dcfce7" in return_heatmap_chart_source
    assert "#fee2e2" in return_heatmap_chart_source
    assert "sharedMaxAbs" in compare_return_heatmap_source
    assert "ReturnHeatmapChart" in compare_return_heatmap_source
    assert "DEFAULT_RETURN_HEATMAP_GRANULARITY" in compare_return_heatmap_source
    assert "DEFAULT_RETURN_HEATMAP_METRIC_MODE" in compare_return_heatmap_source
    assert "RETURN_HEATMAP_GRANULARITY_OPTIONS" in compare_return_heatmap_source
    assert "RETURN_HEATMAP_METRIC_OPTIONS" in compare_return_heatmap_source
    assert "resolveXAxisLabels" in return_heatmap_utils_source
    assert "resolveIsoWeek" in return_heatmap_utils_source
    assert "excess_net_value" in return_heatmap_utils_source
    assert "byDate.set(dateText" in return_heatmap_utils_source
    assert "left.date.getTime() - right.date.getTime()" in return_heatmap_utils_source
    assert "previousPointValue ?? pointValue" in return_heatmap_utils_source
    assert "(end / base) - 1" in return_heatmap_utils_source
    assert "buildReturnHeatmapPanelNote" in return_heatmap_utils_source
    assert "Promise.allSettled" in compare_source
    assert "fetchLibraryCatalog" in catalog_page_source
    assert "searchQuery" in catalog_page_source
    assert "familyFilter" in catalog_page_source
    assert "statusFilter" in catalog_page_source
    assert "sortMode" in catalog_page_source
    assert "v-for=\"(item, index) in filteredItems\"" in catalog_page_source
    assert "fetchLogTail" not in catalog_page_source
    assert "startBacktestRun" in catalog_page_source
    assert "fetchBacktestStatus" in catalog_page_source
    assert 'class="catalog-run-all"' in catalog_page_source
    assert '@run="openBacktestDialog(item)"' in catalog_page_source
    assert 'class="backtest-dialog"' in catalog_page_source
    assert catalog_page_source.count('type="date"') == 2
    assert "date_overrides" in catalog_page_source
    assert "stopBacktestPolling" in catalog_page_source
    assert "CompareToolbar" in catalog_page_source
    assert "log-service-card" not in catalog_page_source
    assert "strategy-record" in card_source
    assert "record-metric" in card_source
    assert "library-run-button" in card_source
    assert "emit('run', props.item.name)" in card_source
    assert "详情" in card_source
    assert "backtest-card-panel" not in card_source
    assert "查看最近日志" not in card_source
    assert 'class="library-result-link"' in card_source
    assert "research-sidebar" not in detail_source
    assert "right-rail" not in detail_source
    assert "detail-links-panel" not in detail_source
    assert "收益与风险" in detail_source
    assert 'grid-template-areas: "chart insight"' in redesign_source
    assert ".research-performance-grid .performance-stat-panel" in redesign_source
    assert 'WEB_DEBUG", "0"' in server_runtime_source
    assert "WEB_SERVE_MODE" in server_runtime_source
    assert "DEFAULT_WEB_THREADS = 4" in server_runtime_source
    assert "threads=web_threads" in server_runtime_source
    assert "WEB_TASK_STATE_DB" in (
        root / "task_coordinator.py"
    ).read_text(encoding="utf-8")
    assert "WEB_CORS_ORIGINS" in server_source
    assert "/api/logs/tail" in server_source
    assert "MarkAreaComponent" in echarts_source
    assert "TimingRegion" in library_types_source
    assert "timing?: TimingPayload" in library_types_source
    assert "timing-background-series" in net_value_source
    assert "normalizeTimingRegions" in net_value_source
    assert "buildTimingMarkAreaData" in net_value_source
    assert "绿色允许开仓，红色禁止开仓" in net_value_source

    assert "summary_by_date?.[date]" in detail_source
    assert "summary?.position_value" in detail_source
    assert "summary?.asset" in detail_source
    assert "row['持仓日']" in detail_source
    assert "row['hold_days']" in detail_source
    assert "row['盈亏']" in detail_source
    assert "inferHoldingDays(buyDate, sellDate)" in detail_source
    assert "readRateValue(returnRateValue)" in detail_source
    assert "ReturnHeatmapPanel" in detail_source
    assert ':baseline-value="activeRange === \'all\' ? 1 : null"' in detail_source
    assert "CompareReturnHeatmapPanel" in compare_source
    assert '<CompareReturnHeatmapPanel :strategies="heatmapStrategies" />' in compare_source


def test_library_summary_prefers_strategy_logic_over_freeform_notes(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    library_root = project_root / "web" / "strategy_library"

    logic_body = """
STRATEGY_META = {
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "use_index_timing": True,
    "use_board_timing": True,
}
STRATEGY_SEMANTICS = {
    "strategy_type": "mean_reversion",
    "holding_period": "short",
    "market": "A_share",
    "timeframe": "daily",
}
STRATEGY_DESCRIPTION = {
    "entry": "mean reversion entry",
    "exit": "mean reversion exit",
    "ranking": "rank by reclaim score",
}
STRATEGY_LIMITS = {
    "max_indicators": 30,
    "max_conditions": 10,
    "max_rolling_window": 250,
}
"""

    _write_library_strategy(
        library_root,
        name="demo_logic",
        module="strategy.py",
        title="Demo Logic",
        summary="这里是一段不应该出现在卡片上的技术说明",
        strategy_body=logic_body,
        cached_meta=None,
    )

    monkeypatch.setattr(library, "_project_root", project_root)
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    item = library.get_library_catalog()["items"][0]
    assert item["summary"] == "买入条件：按策略评分排序后买入前 4 名候选股；卖出条件：出现策略卖出信号后调仓离场；仓位：2*2；风格：综合选股型"
    assert item["strategy_semantics"]["strategy_type"] == "mean_reversion"
    assert item["holding_period"] == "short"
    assert item["strategy_description"]["entry"] == "mean reversion entry"
    assert item["ranking"] == "rank by reclaim score"
    assert item["strategy_limits"]["max_conditions"] == 10


def test_library_catalog_tags_are_hidden():
    tags = library._build_strategy_tags(
        "内置",
        {
            "use_index_timing": True,
            "use_board_timing": True,
            "require_board_member": True,
        },
        {
            "backtest.universe_prefixes": "300,301",
        },
    )

    assert tags == []


def test_api_backtest_run_accepts_per_strategy_date_overrides(monkeypatch):
    captured: dict[str, object] = {}

    def fake_start_library_backtest(names=None, *, date_overrides=None):
        captured["names"] = names
        captured["date_overrides"] = date_overrides
        return True

    monkeypatch.setattr(server_module, "is_running", lambda: False)
    monkeypatch.setattr(server_module, "get_library_catalog", lambda: {"items": [{"name": "demo_alpha"}]})
    monkeypatch.setattr(server_module, "start_library_backtest", fake_start_library_backtest)
    monkeypatch.setattr(server_module, "get_progress", lambda: {"running": True, "total": 1, "completed": 0, "current": "demo_alpha"})

    with app.test_client() as client:
        response = client.post(
            "/api/backtest/run",
            json={
                "names": ["demo_alpha"],
                "date_overrides": {
                    "demo_alpha": {
                        "start_time": "2024-02-01",
                        "end_time": "20240229",
                    }
                },
            },
        )

    assert response.status_code == 200
    assert captured == {
        "names": ["demo_alpha"],
        "date_overrides": {"demo_alpha": {"start_time": "20240201", "end_time": "20240229"}},
    }


def test_api_backtest_run_rejects_unknown_strategy_name(monkeypatch):
    monkeypatch.setattr(server_module, "is_running", lambda: False)
    monkeypatch.setattr(server_module, "get_library_catalog", lambda: {"items": [{"name": "demo_alpha"}]})

    with app.test_client() as client:
        response = client.post("/api/backtest/run", json={"names": ["missing_demo"]})

    assert response.status_code == 404
    assert response.get_json()["error"] == "unknown strategy: missing_demo"


def test_api_backtest_run_validates_single_sided_override_against_strategy_config(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_alpha"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240131\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(server_module, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(server_module, "is_running", lambda: False)
    monkeypatch.setattr(server_module, "get_library_catalog", lambda: {"items": [{"name": "demo_alpha"}]})

    with app.test_client() as client:
        response = client.post(
            "/api/backtest/run",
            json={
                "names": ["demo_alpha"],
                "date_overrides": {"demo_alpha": {"end_time": "20231231"}},
            },
        )

    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid date range for demo_alpha"


def test_api_library_config_redacts_sensitive_values(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_alpha"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "config.ini").write_text(
        "[mysql]\npassword = actual-secret\nhost = 127.0.0.1\n[tushare]\ntoken: actual-token\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(server_module, "LIBRARY_ROOT", library_root)

    with app.test_client() as client:
        response = client.get("/api/library/demo_alpha/config")

    assert response.status_code == 200
    content = response.get_json()["content"]
    assert "actual-secret" not in content
    assert "actual-token" not in content
    assert "password = <redacted>" in content
    assert "token: <redacted>" in content
    assert "host = 127.0.0.1" in content
