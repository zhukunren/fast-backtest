from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from factor_runtime.config import (
    FactorConfig,
    FactorConfigError,
    assert_factor_definition_matches_config,
    load_factor_config,
)
from factor_runtime.contracts import FactorDefinition, FactorEvaluationSpec
from quant_runtime.contracts import RunContract, UniverseEvidence
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import FeatureRef
from quant_runtime.universe import StaticSnapshotUniverseProvider


ROOT = Path(__file__).resolve().parents[1]


def _write_config(path: Path, *, extra: str = "") -> None:
    path.write_text(
        "[factor]\n"
        "name = demo_factor\n"
        "title = Demo Factor\n"
        "family = momentum\n"
        "source_file = factor.py\n"
        "universe_mode = static_snapshot\n"
        "universe_prefixes = 688,300,301\n"
        "universe_label = Growth boards\n"
        "start_date = 20240101\n"
        "end_date = 20241231\n"
        "read_lookback = 5\n"
        "label_tail = 20\n"
        "observation_time = close\n"
        "decision_time = next_open\n"
        "label_price = close\n"
        "horizons = 20,1,5,10\n"
        "quantiles = 5\n"
        "minimum_breadth = 5\n"
        "direction = 1\n"
        "preprocessing = winsorize,zscore\n"
        "neutralization = none\n"
        "tie_policy = average_rank_stable_bucket\n"
        "availability_fields = tradable\n"
        "missing_value_policy = drop\n"
        "benchmark =\n"
        "exact_horizon_policy = calendar_exact\n"
        "missing_horizon_policy = nan\n"
        "objective_horizon = 5\n"
        "qualification_thresholds = {\"min_mean_rank_ic\": 0.02}\n"
        "qualification_comparison = strict\n"
        f"{extra}",
        encoding="utf-8",
    )


def test_factor_config_defaults_are_explicit_and_canonical() -> None:
    config = FactorConfig(name="demo")
    assert config.universe_mode == "static_snapshot"
    assert config.universe_prefixes == ()
    assert config.universe_label == "静态股票快照"
    assert config.read_lookback == 0
    assert config.label_tail == 1
    assert config.observation_time == "close"
    assert config.decision_time == "next_open"
    assert config.label_price == "close"
    assert config.horizons == (1,)
    assert config.quantiles == 5
    assert config.minimum_breadth == 2
    assert config.direction == 1
    assert config.qualification_thresholds == {}
    assert len(config.config_canonical_hash) == 64
    assert config.config_canonical_hash == config.canonical_hash


def test_factor_config_loader_normalizes_sections_order_and_lists(tmp_path: Path) -> None:
    first_path = tmp_path / "first.ini"
    second_path = tmp_path / "second.ini"
    _write_config(first_path)
    _write_config(
        second_path,
        extra="\n[qualification]\nmin_mean_rank_ic = 0.02\n",
    )
    first = load_factor_config(first_path)
    second = load_factor_config(second_path)
    assert first.to_dict() == second.to_dict()
    assert first.config_canonical_hash == second.config_canonical_hash
    assert first.universe_prefixes == ("300", "301", "688")
    assert first.horizons == (1, 5, 10, 20)
    assert first.qualification_thresholds == {"min_mean_rank_ic": 0.02}


@pytest.mark.parametrize(
    "legacy_field",
    ["mode", "prefixes", "label", "start", "end", "lookback", "tail", "strict", "thresholds", "source"],
)
def test_factor_config_mapping_rejects_legacy_field_aliases(legacy_field: str) -> None:
    with pytest.raises(FactorConfigError, match="unsupported factor config fields"):
        FactorConfig.from_mapping({"name": "demo", legacy_field: "legacy"})


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("universe", "mode", "static_snapshot"),
        ("universe", "prefixes", "300"),
        ("window", "start", "20240101"),
        ("qualification", "strict", "true"),
        ("factor", "source", "factor.py"),
    ],
)
def test_factor_config_ini_rejects_legacy_field_aliases(
    tmp_path: Path,
    section: str,
    field: str,
    value: str,
) -> None:
    path = tmp_path / "legacy.ini"
    _write_config(path, extra=f"\n[{section}]\n{field} = {value}\n")

    with pytest.raises(FactorConfigError, match="unsupported config.ini fields"):
        load_factor_config(path)


def test_factor_config_rejects_legacy_threshold_aliases(tmp_path: Path) -> None:
    path = tmp_path / "legacy-threshold.ini"
    _write_config(path, extra='\n[qualification]\nqualification_thresholds = {"mean_rank_ic": 0.02}\n')

    with pytest.raises(FactorConfigError, match="unsupported threshold"):
        load_factor_config(path)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("universe_mode", "point_in_time", "universe_mode"),
        ("read_lookback", "-1", "read_lookback"),
        ("label_tail", "2", "label_tail"),
        ("horizons", "1,0", "horizons"),
        ("direction", "0", "direction"),
        ("observation_time", "tomorrow", "observation_time"),
        ("objective_horizon", "3", "objective_horizon"),
        ("qualification_thresholds", '{"min_coverage": 2}', "min_coverage"),
    ],
)
def test_factor_config_rejects_invalid_values(tmp_path: Path, field: str, value: str, message: str) -> None:
    path = tmp_path / "invalid.ini"
    _write_config(path)
    original = {
        "universe_mode": "static_snapshot",
        "read_lookback": "5",
        "label_tail": "20",
        "horizons": "20,1,5,10",
        "direction": "1",
        "observation_time": "close",
        "objective_horizon": "5",
        "qualification_thresholds": '{"min_mean_rank_ic": 0.02}',
    }[field]
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            f"{field} = {original}",
            f"{field} = {value}",
        ),
        encoding="utf-8",
    )
    with pytest.raises(FactorConfigError, match=message):
        load_factor_config(path)


def test_factor_config_hash_and_run_contract_change_when_config_changes(tmp_path: Path) -> None:
    path = tmp_path / "factor.ini"
    _write_config(path)
    first = load_factor_config(path)
    first_contract = RunContract(
        dataset_id="demo",
        config_canonical_hash=first.config_canonical_hash,
        universe=UniverseEvidence(),
    )
    changed = path.read_text(encoding="utf-8").replace(
        "universe_prefixes = 688,300,301",
        "universe_prefixes = 300,301,600,688",
    )
    path.write_text(changed, encoding="utf-8")
    second = load_factor_config(path)
    second_contract = RunContract(
        dataset_id="demo",
        config_canonical_hash=second.config_canonical_hash,
        universe=UniverseEvidence(),
    )
    assert first.config_canonical_hash != second.config_canonical_hash
    assert first_contract.identity_hash() != second_contract.identity_hash()


def test_source_definition_mismatch_fails_closed() -> None:
    definition = FactorDefinition(
        name="demo_factor",
        primary=FeatureRef("score", node_id="score"),
        universe_prefixes=("300",),
        evaluation=FactorEvaluationSpec(horizons=(1,), quantiles=2, minimum_breadth=2),
        family="momentum",
        title="Demo Factor",
    )
    config = FactorConfig(
        name="demo_factor",
        title="Demo Factor",
        family="momentum",
        universe_prefixes=("688",),
        horizons=(1,),
        quantiles=2,
        minimum_breadth=2,
    )
    with pytest.raises(FactorConfigError, match="source/config mismatch"):
        assert_factor_definition_matches_config(definition, config)


def test_m5_config_drives_universe_and_excludes_main_board() -> None:
    config = load_factor_config(ROOT / "web/factor_library/m5/config.ini", expected_name="m5")
    frame = pd.DataFrame(
        {
            "stock_code": ["300001.SZ", "301001.SZ", "688001.SH", "600001.SH"],
            "trade_date": ["2024-01-02"] * 4,
        }
    )
    row_space = RowSpace.from_frame(frame)
    universe = StaticSnapshotUniverseProvider(
        row_space.stock_codes,
        code_prefixes=config.universe_prefixes,
    ).resolve(row_space)
    selected = {
        row_space.stock_codes[int(asset_id)]
        for row, asset_id in enumerate(row_space.asset_id_by_row)
        if universe.mask[row]
    }
    assert selected == {"300001.SZ", "301001.SZ", "688001.SH"}
    assert "600001.SH" not in selected


def test_factor_config_to_dict_is_json_serializable() -> None:
    config = FactorConfig(name="demo")
    json.dumps(config.to_dict(), ensure_ascii=True, sort_keys=True)


def test_shared_read_contract_preserves_defaults_precedence_and_identity(tmp_path: Path) -> None:
    from core.factor_config import load_factor_config as read_config

    path = tmp_path / "config.ini"
    path.write_text("[factor]\nname = demo\nhorizons = 1,5\nquantiles = 7\n"
                    "[evaluation]\nhorizons =\nquantiles = 3\n", encoding="utf-8")
    shared = read_config(path)
    owned = load_factor_config(path)
    assert owned == FactorConfig(name="demo", horizons=(1, 5), quantiles=3)
    assert shared.to_dict() == owned.to_dict()
    assert shared.run_contract_fields() == owned.run_contract_fields()
    assert shared.config_canonical_hash == owned.config_canonical_hash
