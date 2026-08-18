from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import web.library as library
import web.library_metadata as library_metadata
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


def test_execution_rules_expand_source_thresholds_and_shared_helpers(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    strategy_path = project_root / "strategy.py"
    helper_path = project_root / "helpers.py"
    _write_strategy_module(
        helper_path,
        """
def market_ok(df):
    return (df["close"] >= df["ma20"]) & (df["ma20"] > df["ma60"])
""",
    )
    _write_strategy_module(
        strategy_path,
        """
from helpers import market_ok

PARAMS = {
    "buy_floor": _env_float("BUY_FLOOR", -0.12),
    "cooldown": _env_int("COOLDOWN", 5),
}

def build_signals(df):
    recent_buy = df.groupby("stock_code")["buy_signal"].transform(
        lambda values: values.rolling(PARAMS["cooldown"]).max().shift(1).fillna(0)
    )
    pull_buy = (
        (df["rf"] > 32)
        & (df["ret_5"].between(PARAMS["buy_floor"], 0.08))
    )
    pull_buy = pull_buy & (recent_buy == 0) & market_ok(df)
    buy_cond = pull_buy
    sell_cond = (
        (df["holding_days"] >= 7)
        | (df["rf"] > 62)
        | (df["ret_1"] < -0.05)
    )
    return buy_cond, sell_cond

def build_time_ok(index_df):
    return (index_df["ma7"] >= index_df["ma52"]) & (index_df["close"] > index_df["ma52"])
""",
    )
    monkeypatch.setattr(library_metadata, "_project_root", project_root)

    rules = library_metadata._extract_strategy_execution_rules(
        strategy_path,
        {
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "require_board_member": True,
        },
        {
            "backtest.universe_prefixes": "300,301",
            "backtest.exclude_bj": "1",
            "backtest.exclude_st": "1",
        },
        {"data": "日线 OHLCV 与成交量数据"},
        top_n=6,
    )

    assert rules["source"] == "static_ast"
    assert any("5日收益" in item and "-12%" in item and "8%" in item for item in rules["buy"])
    assert sum(item.count("回撤修复入口：") for item in rules["buy"]) == 1
    assert any("最近 5 个交易日内未重复触发" in item for item in rules["buy"])
    assert any("7" in item for item in rules["sell"])
    assert rules["timing"]
    assert rules["ranking"] == [
        "候选按score 降序排序",
        "每轮最多取排序前 6 名进入组合",
    ]
    assert rules["universe"] == [
        "股票代码前缀：300、301",
        "排除北交所标的",
        "排除 ST 标的",
        "仅保留指定板块成员",
    ]
    assert rules["dependencies"] == ["已静态展开共享函数：helpers.market_ok"]
    assert rules["diagnostics"] == [
        "部分 PARAMS 使用环境变量覆盖；当前展示按源码默认值解析，实际运行环境变量优先。"
    ]
    assert rules["condition_tree"]["buy"]["operator"] == "and"
    assert rules["condition_tree"]["sell"]["operator"] == "or"
    assert rules["condition_tree"]["timing"]["operator"] == "and"
    assert rules["source_lines"]["buy"]
    assert rules["source_lines"]["sell"]

    disabled_timing_rules = library_metadata._extract_strategy_execution_rules(
        strategy_path,
        {"sort_spec": ["-score"]},
        {},
        {},
        top_n=6,
    )
    assert "timing" not in disabled_timing_rules
    assert all("build_time_ok" not in item for item in disabled_timing_rules.get("dependencies", []))


def test_execution_rules_manifest_is_authoritative_and_reports_stale_source(tmp_path, monkeypatch):
    project_root = tmp_path / "manifest_project"
    strategy_path = project_root / "strategy.py"
    _write_strategy_module(
        strategy_path,
        """
def build_signals(df):
    buy_cond = df["close"] > df["ma20"]
    sell_cond = df["close"] < df["ma20"]
    return buy_cond, sell_cond
""",
    )
    source_sha256 = hashlib.sha256(strategy_path.read_bytes()).hexdigest()
    (project_root / "execution_rules.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "source": {"file": "strategy.py", "sha256": source_sha256},
                "buy": {
                    "all": ["RSI(4) 上穿 32", "5日收益 > -12%"],
                    "any": ["下影线/收盘价 > 0.8%", "收阳"],
                },
                "sell": ["持有满 7 个交易日"],
                "timing": ["指数收盘价 > 20日均线"],
                "risk": ["单日跌幅 ≤ -5%"],
                "ranking": ["score 降序，取前 6 名"],
                "universe": ["股票代码前缀：300、301"],
                "indicators": [
                    {
                        "name": "N日收盘收益率",
                        "purpose": "衡量多周期涨跌",
                        "formula": ["R_N(t) = C_t ÷ C_(t-N) - 1"],
                        "variables": ["C_t：当日收盘价"],
                        "parameters": ["N=1、5、20"],
                        "usage": ["R_5用于买入"],
                        "notes": ["不是持仓收益"],
                    }
                ],
                "investor_explanation": {
                    "buy": {
                        "summary": "先满足共同条件，再满足一种买入情形。",
                        "groups": [
                            {
                                "title": "共同条件",
                                "logic": "全部满足",
                                "items": [
                                    {
                                        "title": "均线接近",
                                        "description": "5日均线最多比10日均线低0.5%。",
                                        "example": "10日均线为10元时，5日均线至少9.95元。",
                                    }
                                ],
                            }
                        ],
                    },
                    "sell": {
                        "summary": "任意一项成立就卖出。",
                        "groups": [
                            {
                                "title": "到期卖出",
                                "items": [
                                    {
                                        "description": "买入信号后第4个交易日退出。",
                                    }
                                ],
                            }
                        ],
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(library_metadata, "_project_root", project_root)

    rules = library_metadata._extract_strategy_execution_rules(
        strategy_path,
        {},
        {},
        {},
    )

    assert rules["source"] == "manifest"
    assert rules["source_status"] == "verified"
    assert rules["buy"] == [
        "同时满足：RSI(4) 上穿 32；5日收益 > -12%",
        "任一满足：下影线/收盘价 > 0.8%；收阳",
    ]
    assert rules["sell"] == ["持有满 7 个交易日"]
    assert rules["timing"] == ["指数收盘价 > 20日均线"]
    assert rules["risk"] == ["单日跌幅 ≤ -5%"]
    assert rules["indicators"] == [
        {
            "name": "N日收盘收益率",
            "purpose": "衡量多周期涨跌",
            "formula": ["R_N(t) = C_t ÷ C_(t-N) - 1"],
            "variables": ["C_t：当日收盘价"],
            "parameters": ["N=1、5、20"],
            "usage": ["R_5用于买入"],
            "notes": ["不是持仓收益"],
        }
    ]
    assert rules["investor_explanation"] == {
        "buy": {
            "summary": "先满足共同条件，再满足一种买入情形。",
            "groups": [
                {
                    "title": "共同条件",
                    "logic": "全部满足",
                    "items": [
                        {
                            "title": "均线接近",
                            "description": "5日均线最多比10日均线低0.5%。",
                            "example": "10日均线为10元时，5日均线至少9.95元。",
                        }
                    ],
                }
            ],
        },
        "sell": {
            "summary": "任意一项成立就卖出。",
            "groups": [
                {
                    "title": "到期卖出",
                    "items": [{"description": "买入信号后第4个交易日退出。"}],
                }
            ],
        },
    }

    strategy_path.write_text(strategy_path.read_text(encoding="utf-8") + "\n# source changed\n", encoding="utf-8")
    stale_rules = library_metadata._extract_strategy_execution_rules(strategy_path, {}, {}, {})
    assert stale_rules["source"] == "manifest"
    assert stale_rules["source_status"] == "stale"
    assert any("源码指纹不一致" in item for item in stale_rules["diagnostics"])


def test_post_burst_manifest_explains_investor_units_and_calculations():
    strategy_path = ROOT / "web" / "strategy_library" / "codex_post_burst_quiet_reclaim" / "strategy.py"

    rules = library_metadata._extract_strategy_execution_rules(strategy_path, {}, {}, {})

    assert rules["source_status"] == "verified"
    explanation_text = json.dumps(rules["investor_explanation"], ensure_ascii=False)
    assert "3,000表示3,000千元，即300万元" in explanation_text
    assert "MA10 × 0.995" in explanation_text
    assert "不是MA10 × 0.95" in explanation_text
    assert "（收盘价 - 当日最低价）÷（当日最高价 - 当日最低价）× 100%" in explanation_text
    assert "不是从本次买入价计算的持仓收益" in explanation_text
    for opaque_term in ("新鲜爆发修复", "爆发后整理质量", "有效区间", "按行情数据口径"):
        assert opaque_term not in explanation_text


def test_all_manifest_investor_explanations_are_user_facing():
    manifest_paths = sorted(
        (ROOT / "web" / "strategy_library").glob("*/execution_rules.json"),
        key=lambda path: path.parent.name.casefold(),
    )
    assert manifest_paths

    forbidden_terms = (
        "源码",
        "包装器",
        "复用",
        "strategy.py",
        "candidate_priority",
        "模块",
        "函数",
        "运行环境",
        "环境变量",
        "原始信号",
        "按指标排序",
        "筛选参数",
    )
    for manifest_path in manifest_paths:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        explanation = manifest.get("investor_explanation")
        strategy_name = manifest_path.parent.name
        assert isinstance(explanation, dict), strategy_name
        for side in ("buy", "sell"):
            side_explanation = explanation.get(side)
            assert isinstance(side_explanation, dict), (strategy_name, side)
            assert str(side_explanation.get("summary") or "").strip(), (strategy_name, side)
            groups = side_explanation.get("groups")
            assert isinstance(groups, list) and groups, (strategy_name, side)
            for group in groups:
                assert isinstance(group, dict), (strategy_name, side)
                assert str(group.get("title") or "").strip(), (strategy_name, side)
                items = group.get("items")
                assert isinstance(items, list) and items, (strategy_name, side)
                for item in items:
                    assert isinstance(item, dict), (strategy_name, side)
                    assert str(item.get("title") or "").strip(), (strategy_name, side)
                    assert str(item.get("description") or "").strip(), (strategy_name, side)
        explanation_text = json.dumps(explanation, ensure_ascii=False)
        for forbidden_term in forbidden_terms:
            assert forbidden_term not in explanation_text, (
                f"{strategy_name}: investor explanation contains {forbidden_term!r}"
            )


def test_specialized_market_explanations_define_calculation_contracts():
    manifest_paths = sorted(
        (ROOT / "web" / "strategy_library").glob("*/execution_rules.json"),
        key=lambda path: path.parent.name.casefold(),
    )
    explanation_text = {
        path.parent.name: json.dumps(
            json.loads(path.read_text(encoding="utf-8"))["investor_explanation"],
            ensure_ascii=False,
        )
        for path in manifest_paths
    }

    gap_regime_strategies = {
        "codex_2021_now_deep_gap_reversal_3x2",
        "codex_2021_now_growth_acceptance_3x2",
        "codex_2021_now_opening_gap_rejection_3x2",
    }
    for strategy_name in gap_regime_strategies:
        text = explanation_text[strategy_name]
        for required_text in (
            "涨幅超过9.5%",
            "算术平均",
            "不包含信号当天",
            "样本标准差",
            "此前3日",
            "不高于-12%",
            "不高于50%",
            "平均高于0%",
            "中位数不高于2%",
        ):
            assert required_text in text, (strategy_name, required_text)

    market_repair_strategies = {
        "codex_2021_now_breadth_thrust_leaders_3x2",
        "codex_2021_now_dormant_range_breakout_3x2",
        "codex_2021_now_dual_horizon_restart_3x2",
        "codex_2021_now_failed_floor_reclaim_3x2",
        "codex_2021_now_growth_pullback_rebound_3x2",
    }
    for strategy_name in market_repair_strategies:
        text = explanation_text[strategy_name]
        for required_text in (
            "收盘价 ÷ 开盘价－1",
            "收涨股票数 ÷ 当天可比较股票总数",
            "算术平均",
            "不包含当天",
            "20日涨跌幅",
            "不高于-12%",
        ):
            assert required_text in text, (strategy_name, required_text)


def test_strategy_thresholds_do_not_use_overfitted_decimal_precision():
    decimal_literal = re.compile(
        r"(?<![\w.])(?:\d+\.\d+|\.\d+)(?:[eE][+-]?\d+)?"
    )
    paths = sorted(
        [
            *ROOT.glob("web/strategy_library/*/strategy.py"),
            *ROOT.glob("web/strategy_library/*/execution_rules.json"),
        ],
        key=lambda path: str(path).casefold(),
    )
    assert paths

    for path in paths:
        text = path.read_text(encoding="utf-8")
        for match in decimal_literal.finditer(text):
            mantissa = re.split(r"[eE]", match.group(0), maxsplit=1)[0]
            fraction = mantissa.split(".", 1)[1].rstrip("0")
            assert len(fraction) <= 3, (
                f"{path.parent.name}: over-precise decimal {match.group(0)!r}"
            )


def test_execution_manifests_do_not_claim_cross_strategy_reuse():
    for manifest_path in sorted(
        (ROOT / "web" / "strategy_library").glob("*/execution_rules.json"),
        key=lambda path: path.parent.name.casefold(),
    ):
        manifest_text = manifest_path.read_text(encoding="utf-8")
        assert "已静态展开共享函数" not in manifest_text, manifest_path.parent.name


def test_invalid_execution_rules_manifest_falls_back_to_ast(tmp_path, monkeypatch):
    project_root = tmp_path / "invalid_manifest_project"
    strategy_path = project_root / "strategy.py"
    _write_strategy_module(
        strategy_path,
        """
def build_signals(df):
    buy_cond = df["close"] > df["ma20"]
    sell_cond = df["close"] < df["ma20"]
    return buy_cond, sell_cond
""",
    )
    (project_root / "execution_rules.json").write_text("{invalid", encoding="utf-8")
    monkeypatch.setattr(library_metadata, "_project_root", project_root)

    rules = library_metadata._extract_strategy_execution_rules(strategy_path, {}, {}, {})

    assert rules["source"] == "static_ast"
    assert any("已回退到源码静态解析" in item for item in rules["diagnostics"])
    assert rules["buy"] == ["收盘价 > 20日均线"]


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
    alpha_source = library_root / "demo_alpha" / "strategy.py"
    (alpha_source.parent / "execution_rules.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "source": {
                    "file": "strategy.py",
                    "sha256": hashlib.sha256(alpha_source.read_bytes()).hexdigest(),
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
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
    assert items[0]["execution_rules"]["source"] == "manifest"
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
        detail_payload = client.get("/api/library/demo_alpha/detail").get_json()
        assert detail_payload["execution_rules"] == detail_payload["catalog_entry"]["execution_rules"]
        assert detail_payload["execution_rules"]["source_status"] == "verified"

        index_page = client.get("/")
        assert index_page.status_code == 200
        index_html = index_page.get_data(as_text=True)
        assert 'id="app"' in index_html
        assert "/__frontend/" in index_html

        detail_page = client.get("/strategy/demo_alpha")
        assert detail_page.status_code == 200
        assert 'id="app"' in detail_page.get_data(as_text=True)

        compare_page = client.get("/compare")
        assert compare_page.status_code == 200
        assert 'id="app"' in compare_page.get_data(as_text=True)

        for legacy_asset in (
            "/static/library.js",
            "/static/legacy-auth.js",
            "/static/legacy-auth.css",
        ):
            assert client.get(legacy_asset).status_code == 404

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


def test_index_ignores_legacy_selector_when_vue_manifest_exists(tmp_path, monkeypatch):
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
    assert 'id="app"' in text
    assert 'id="compare-view"' not in text


def test_index_returns_service_unavailable_without_vue_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(server_module, "_frontend_dist_root", tmp_path / "missing-dist")
    monkeypatch.delenv("WEB_VUE_DEV_SERVER", raising=False)

    with app.test_client() as client:
        response = client.get("/")

    assert response.status_code == 503
    assert response.get_data(as_text=True) == "frontend build not found"


def test_frontend_visualization_panels_register_required_echarts_modules_and_payload_fallbacks():
    root = Path(__file__).resolve().parents[1]
    echarts_source = (root / "frontend" / "src" / "lib" / "echarts.ts").read_text(encoding="utf-8")
    detail_source = (root / "frontend" / "src" / "features" / "detail" / "StrategyDetailPage.vue").read_text(encoding="utf-8")
    performance_source = (root / "frontend" / "src" / "features" / "detail" / "components" / "DetailPerformanceSection.vue").read_text(encoding="utf-8")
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
    workbench_style_source = (root / "frontend" / "src" / "features" / "detail" / "strategy-detail-workbench.css").read_text(encoding="utf-8")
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
    assert ".strategy-workbench-v2" in workbench_style_source
    assert ".strategy-logic-panel" in workbench_style_source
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
    assert "ReturnHeatmapPanel" in performance_source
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
