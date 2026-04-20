from __future__ import annotations

import json
import sys
from pathlib import Path

import web.library as library
import web.server as server_module
from web.server import app


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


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

    if cached_meta is not None:
        cache_dir = strategy_dir / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "meta.json").write_text(
            json.dumps(cached_meta, ensure_ascii=False),
            encoding="utf-8",
        )


def test_library_catalog_and_api_return_structured_catalog(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    library_root = project_root / "web" / "strategy_library"

    _write_strategy_module(
        project_root / "strategies" / "builtin" / "demo_alpha.py",
        """
class Strategy:
    STRATEGY_META = {
        "top_n": 8,
        "sort_spec": ["-score"],
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
    }
""".strip(),
    )
    _write_strategy_module(
        project_root / "strategies" / "validated" / "demo_beta.py",
        """
STRATEGY_META = {
    "top_n": 12,
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "portfolio_num_j": 6,
    "portfolio_num_i": 2,
}
""".strip(),
    )

    _write_library_strategy(
        library_root,
        name="demo_alpha",
        module="strategies.builtin.demo_alpha",
        title="demo_alpha",
        summary="内置候选，已有缓存",
        cached_meta={
            "run_id": "20260314_220000_00001",
            "timestamp": "2026-03-14T22:00:00",
            "duration_sec": 6.5,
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
        module="strategies.validated.demo_beta",
        title="Demo Beta",
        summary="候选函数，等待回测",
        cached_meta=None,
    )

    monkeypatch.setattr(library, "_project_root", project_root)
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    catalog = library.get_library_catalog()
    assert sorted(catalog.keys()) == ["filters", "items", "overview"]
    assert catalog["overview"]["total"] == 2
    assert catalog["overview"]["cached"] == 1
    assert catalog["overview"]["completed"] == 1
    assert catalog["overview"]["positive"] == 1

    items = catalog["items"]
    assert [item["name"] for item in items] == ["demo_alpha", "demo_beta"]
    assert items[0]["family"] == "builtin"
    assert items[0]["status"] == "completed"
    assert items[0]["summary"] == "买入条件：按策略评分排序后买入前 8 名候选股；卖出条件：出现策略卖出信号后调仓离场；仓位：4*2；风格：综合选股型"
    assert items[0]["buy_logic"] == "按策略评分排序后买入前 8 名候选股"
    assert items[0]["sell_logic"] == "出现策略卖出信号后调仓离场"
    assert items[0]["position_text"] == "4*2"
    assert items[0]["style_label"] == "综合选股型"
    assert items[0]["portfolio_label"] == "4x2"
    assert items[0]["local_source_file"] == "strategy.py"
    assert items[0]["rank"] == 1
    assert items[1]["family"] == "validated"
    assert items[1]["status"] == "idle"
    assert items[1]["title"] == "Demo Beta"
    assert items[1]["summary"] == "买入条件：按策略评分排序后买入前 12 名候选股；卖出条件：出现策略卖出信号后调仓离场；仓位：6*2；风格：综合选股型"
    assert items[1]["buy_logic"] == "按策略评分排序后买入前 12 名候选股"
    assert items[1]["sell_logic"] == "出现策略卖出信号后调仓离场"
    assert items[1]["position_text"] == "6*2"
    assert items[1]["style_label"] == "综合选股型"
    assert items[1]["local_source_file"] == "strategy.py"

    assert (library_root / "demo_alpha" / "strategy.py").read_text(encoding="utf-8").strip().startswith("class Strategy:")
    assert (library_root / "demo_beta" / "strategy.py").read_text(encoding="utf-8").strip().startswith("STRATEGY_META = {")

    families = {item["value"] for item in catalog["filters"]["families"]}
    statuses = {item["value"] for item in catalog["filters"]["statuses"]}
    assert {"all", "builtin", "validated"} <= families
    assert {"all", "completed", "idle"} <= statuses

    with app.test_client() as client:
        response = client.get("/api/library")
        assert response.status_code == 200
        payload = response.get_json()
        index_page = client.get("/")
        assert index_page.status_code == 200
        index_html = index_page.get_data(as_text=True)
        assert 'id="backtest-selected-btn"' in index_html
        assert 'id="backtest-all-btn"' in index_html
        assert "await globalThis.load();" in index_html
        assert "function renderNetValueChart(entry, nvData)" not in index_html
        assert "async function load()" not in index_html
        assert ".trade-tag.shares-scaled" in index_html
        assert ".holding-shares-inline" in index_html
        assert ".holding-stock-list" in index_html
        assert ".holding-stock-inline" in index_html
        assert ".trade-tag.pnl-profit" in index_html
        assert ".trade-tag.pnl-loss" in index_html
        assert ".holdings-summary-grid.compact" in index_html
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
        detail_page = client.get("/strategy/demo_alpha")
        assert detail_page.status_code == 200
        assert 'id="detail-view"' in detail_page.get_data(as_text=True)
        compare_page = client.get("/compare")
        assert compare_page.status_code == 200
        assert 'id="compare-view"' in compare_page.get_data(as_text=True)

    assert payload["overview"]["total"] == 2
    assert payload["items"][0]["name"] == "demo_alpha"


def test_library_summary_prefers_strategy_logic_over_freeform_notes(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    library_root = project_root / "web" / "strategy_library"

    _write_strategy_module(
        project_root / "strategies" / "builtin" / "demo_logic.py",
        """
STRATEGY_META = {
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "use_index_timing": True,
    "use_board_timing": True,
}
""".strip(),
    )

    _write_library_strategy(
        library_root,
        name="demo_logic",
        module="strategies.builtin.demo_logic",
        title="Demo Logic",
        summary="这里是一段不应该出现在卡片上的技术说明",
        cached_meta=None,
    )

    monkeypatch.setattr(library, "_project_root", project_root)
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    item = library.get_library_catalog()["items"][0]
    assert item["summary"] == "买入条件：按策略评分排序后买入前 4 名候选股；卖出条件：出现策略卖出信号后调仓离场；仓位：2*2；风格：综合选股型"


def test_api_backtest_run_accepts_per_strategy_date_overrides(monkeypatch):
    captured: dict[str, object] = {}

    def fake_start_library_backtest(names=None, *, date_overrides=None):
        captured["names"] = names
        captured["date_overrides"] = date_overrides
        return True

    monkeypatch.setattr(server_module, "is_running", lambda: False)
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
