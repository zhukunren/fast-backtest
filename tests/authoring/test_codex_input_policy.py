import json
from pathlib import Path

import pytest

from tests.support.codex_input_contract import capability_fixture, extended_catalog
from web.domains.codex.requests.contract import authoring_capabilities, normalize_request

FIXTURE = Path(__file__).resolve().parents[2] / "web/frontend/src/features/codex/codexCapabilities.fixture.json"


def test_vue_fixture_matches_the_actual_backend_contract():
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == capability_fixture()


@pytest.mark.parametrize(
    "engine,demo",
    [
        ("preset_a", "fixed_weights"),
        ("preset_b", "target_weights"),
        ("slot_broker", "slots"),
        ("broker", None),
        ("legacy", None),
        ("slot", None),
    ],
)
def test_demonstration_is_selected_from_execution_semantics(engine, demo):
    catalog, labels = extended_catalog()
    caps = authoring_capabilities(engine_catalog=catalog, engine_labels=labels)
    entry = next(item for item in caps["engines"] if item["id"] == engine)
    assert entry["profiles"]["curve"]["demo_kind"] == demo
    assert caps["modes"][-1]["input_policy"]["demo_kind"] is None


@pytest.mark.parametrize(
    "engine,fields,kind,model",
    [
        (
            "preset_a",
            {"target_weights": {"300001.SZ": 1.0}, "rebalance_frequency": "month_start"},
            "fixed_weights",
            False,
        ),
        (
            "preset_b",
            {"target_exposure": 0.6, "max_positions": 4, "rebalance_frequency": "month_end"},
            "target_weights",
            True,
        ),
    ],
)
def test_new_names_advertise_and_accept_the_matching_form(engine, fields, kind, model):
    catalog, labels = extended_catalog()
    caps = authoring_capabilities(engine_catalog=catalog, engine_labels=labels)
    entry = next(item for item in caps["engines"] if item["id"] == engine)
    assert entry["selectable"]
    assert entry["profiles"]["curve"]["input_kind"] == kind
    assert entry["profiles"]["curve"]["requires_model"] is model
    request = dict(
        requirement="测试",
        portfolio_engine=engine,
        run_mode="curve",
        start_date="20240101",
        end_date="20250101",
        min_return=0.1,
        **fields,
    )
    result = normalize_request(request, engine_catalog=catalog, engine_labels=labels)
    assert result["portfolio_engine"] == engine
    assert "portfolio_num_j" not in result
    with pytest.raises(ValueError, match="不使用组合槽位参数"):
        normalize_request({**request, "portfolio_num_j": 3}, engine_catalog=catalog, engine_labels=labels)


def test_invalid_mode_or_weight_schedule_still_fails_closed():
    catalog, labels = extended_catalog()
    request = dict(
        requirement="测试",
        portfolio_engine="preset_a",
        run_mode="assess",
        start_date="20240101",
        end_date="20250101",
        min_win_rate=0.5,
    )
    with pytest.raises(ValueError, match="不支持此运行模式"):
        normalize_request(request, engine_catalog=catalog, engine_labels=labels)
    request.update(
        run_mode="curve",
        min_win_rate=None,
        min_return=0.1,
        target_weights={"300001.SZ": 1},
        rebalance_frequency="month_end",
    )
    with pytest.raises(ValueError, match="固定组合调仓频率"):
        normalize_request(request, engine_catalog=catalog, engine_labels=labels)
