from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from strategies import load_strategy
from strategies.strategy_loader import NativeV2ModuleStrategy
from tests_support import temporary_env


def _write_base_strategy_file(path: Path) -> None:
    path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.base import BaseStrategy\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = {\n"
        "        'sort_spec': ['-score'],\n"
        "        'portfolio_num_j': 1,\n"
        "        'portfolio_num_i': 1,\n"
        "    }\n\n"
        "    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:\n"
        "        return df.assign(score=1.0)\n",
        encoding="utf-8",
    )


def test_load_strategy_rejects_function_only_module(tmp_path: Path) -> None:
    strategy_path = tmp_path / "function_only_strategy.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "STRATEGY_META = {\n"
        "    'sort_spec': ['-score'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "def trade_function(df: pd.DataFrame) -> pd.DataFrame:\n"
        "    return df.assign(score=1.0)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"class Strategy\(BaseStrategy\)"):
        load_strategy(str(strategy_path))


def test_load_strategy_accepts_v2_native_module_without_base_strategy(tmp_path: Path) -> None:
    strategy_path = tmp_path / "v2_native_panel_strategy.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "STRATEGY_META = {\n"
        "    'sort_spec': ['-score'],\n"
        "    'price_columns': ['trade_date', 'stock_code', 'open', 'high', 'low', 'close', 'volume'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "def build_v2_signals(panel: pd.DataFrame) -> pd.DataFrame:\n"
        "    return panel.loc[:, ['trade_date', 'stock_code']].assign(side='long', score=1.0)\n",
        encoding="utf-8",
    )

    strategy = load_strategy(str(strategy_path), engine="v2")

    assert isinstance(strategy, NativeV2ModuleStrategy)
    assert strategy.STRATEGY_META["portfolio_num_j"] == 1
    signals = strategy.build_v2_signals(
        pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["000001.SZ"]})
    )
    assert signals["side"].tolist() == ["long"]


def test_load_strategy_keeps_v1_rejection_for_v2_native_module(tmp_path: Path) -> None:
    strategy_path = tmp_path / "v2_native_panel_strategy.py"
    strategy_path.write_text(
        "STRATEGY_META = {'sort_spec': ['-score'], 'portfolio_num_j': 1, 'portfolio_num_i': 1}\n"
        "def build_v2_signals(panel):\n"
        "    return panel\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"class Strategy\(BaseStrategy\)"):
        load_strategy(str(strategy_path))


def test_load_strategy_accepts_helper_exported_strategy_class(tmp_path: Path) -> None:
    strategy_path = tmp_path / "helper_strategy.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.factory import create_strategy_class\n\n"
        "STRATEGY_META = {\n"
        "    'sort_spec': ['-score'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "def build_time_ok(stock_code: str) -> pd.DataFrame:\n"
        "    return pd.DataFrame({'trade_date': pd.to_datetime(['2024-01-02']), 'time_ok': [True]})\n\n"
        "def trade_function(df: pd.DataFrame) -> pd.DataFrame:\n"
        "    return df.assign(score=1.0)\n\n"
        "Strategy = create_strategy_class(\n"
        "    trade_function=trade_function,\n"
        "    strategy_meta=STRATEGY_META,\n"
        "    build_time_ok=build_time_ok,\n"
        ")\n",
        encoding="utf-8",
    )

    strategy = load_strategy(str(strategy_path))
    result = strategy.trade_function(
        pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "stock_code": ["000001.SZ"],
            }
        )
    )

    assert strategy.STRATEGY_META["portfolio_num_j"] == 1
    assert "score" in result.columns
    timing_df = strategy.build_time_ok("000001.SZ")
    assert bool(timing_df["time_ok"].iloc[0]) is True


def test_load_strategy_accepts_helper_exported_panel_feature_hook(tmp_path: Path) -> None:
    strategy_path = tmp_path / "panel_hook_strategy.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.factory import create_strategy_class\n\n"
        "STRATEGY_META = {\n"
        "    'sort_spec': ['-score'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:\n"
        "    return panel.assign(volume_rank_pct=0.2)\n\n"
        "def trade_function(df: pd.DataFrame) -> pd.DataFrame:\n"
        "    return df.assign(score=df['volume_rank_pct'])\n\n"
        "Strategy = create_strategy_class(\n"
        "    trade_function=trade_function,\n"
        "    strategy_meta=STRATEGY_META,\n"
        "    build_panel_features=build_panel_features,\n"
        ")\n",
        encoding="utf-8",
    )

    strategy = load_strategy(str(strategy_path))
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["000001.SZ"],
            "volume": [100.0],
        }
    )

    enriched = strategy.build_panel_features(panel)
    result = strategy.trade_function(enriched)

    assert enriched["volume_rank_pct"].tolist() == [0.2]
    assert result["score"].tolist() == [0.2]


def test_load_strategy_accepts_helper_exported_panel_signal_hook(tmp_path: Path) -> None:
    strategy_path = tmp_path / "panel_signal_hook_strategy.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.factory import create_strategy_class\n\n"
        "STRATEGY_META = {\n"
        "    'sort_spec': ['-score'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:\n"
        "    out = panel.copy()\n"
        "    out['score'] = 1.0\n"
        "    out['direction'] = 'buy'\n"
        "    return out\n\n"
        "def trade_function(df: pd.DataFrame) -> pd.DataFrame:\n"
        "    return df.assign(score=1.0)\n\n"
        "Strategy = create_strategy_class(\n"
        "    trade_function=trade_function,\n"
        "    strategy_meta=STRATEGY_META,\n"
        "    build_panel_signals=build_panel_signals,\n"
        ")\n",
        encoding="utf-8",
    )

    strategy = load_strategy(str(strategy_path))
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["000001.SZ"],
        }
    )

    signals = strategy.build_panel_signals(panel)

    assert signals["direction"].tolist() == ["buy"]
    assert signals["score"].tolist() == [1.0]


def test_load_strategy_rejects_external_path_without_explicit_opt_in() -> None:
    with tempfile.TemporaryDirectory(prefix="external_strategy_") as tmp_dir:
        strategy_path = Path(tmp_dir) / "external_strategy.py"
        _write_base_strategy_file(strategy_path)

        assert not str(strategy_path.resolve()).startswith(str(Path.cwd().resolve()))

        with temporary_env({"ALLOW_UNSAFE_STRATEGY_PATH": None}, reload_config=False):
            with pytest.raises(PermissionError, match="ALLOW_UNSAFE_STRATEGY_PATH=1"):
                load_strategy(str(strategy_path))


def test_load_strategy_allows_external_path_with_explicit_opt_in(caplog: pytest.LogCaptureFixture) -> None:
    with tempfile.TemporaryDirectory(prefix="external_strategy_") as tmp_dir:
        strategy_path = Path(tmp_dir) / "external_strategy.py"
        _write_base_strategy_file(strategy_path)

        with temporary_env({"ALLOW_UNSAFE_STRATEGY_PATH": "1"}, reload_config=False):
            with caplog.at_level("WARNING", logger="strategies.strategy_loader"):
                strategy = load_strategy(str(strategy_path))

    result = strategy.trade_function(
        pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "stock_code": ["000001.SZ"],
            }
        )
    )

    assert result["score"].tolist() == [1.0]
    assert "loading_strategy_outside_repo" in caplog.text


def test_load_strategy_rejects_sibling_path_that_only_shares_string_prefix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_root = tmp_path / "repo"
    fake_root.mkdir()
    sibling_dir = tmp_path / "repo_clone"
    sibling_dir.mkdir()
    strategy_path = sibling_dir / "external_strategy.py"
    _write_base_strategy_file(strategy_path)

    monkeypatch.chdir(fake_root)

    with temporary_env({"ALLOW_UNSAFE_STRATEGY_PATH": None}, reload_config=False):
        with pytest.raises(PermissionError, match="ALLOW_UNSAFE_STRATEGY_PATH=1"):
            load_strategy(str(strategy_path))


def test_load_strategy_rejects_non_dict_strategy_meta(tmp_path: Path) -> None:
    strategy_path = tmp_path / "invalid_meta_strategy.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.base import BaseStrategy\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = None\n\n"
        "    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:\n"
        "        return df.assign(score=1.0)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="STRATEGY_META 必须为 dict"):
        load_strategy(str(strategy_path))


def test_load_strategy_rejects_index_timing_without_build_time_ok(tmp_path: Path) -> None:
    strategy_path = tmp_path / "missing_build_time_ok.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.base import BaseStrategy\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = {\n"
        "        'sort_spec': ['-score'],\n"
        "        'portfolio_num_j': 1,\n"
        "        'portfolio_num_i': 1,\n"
        "        'use_index_timing': True,\n"
        "    }\n\n"
        "    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:\n"
        "        return df.assign(score=1.0)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="build_time_ok"):
        load_strategy(str(strategy_path))


def test_load_strategy_rejects_market_rank_without_build_market_features(tmp_path: Path) -> None:
    strategy_path = tmp_path / "missing_build_market_features.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.base import BaseStrategy\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = {\n"
        "        'sort_spec': ['+market_rank'],\n"
        "        'portfolio_num_j': 1,\n"
        "        'portfolio_num_i': 1,\n"
        "        'use_market_rank': True,\n"
        "    }\n\n"
        "    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:\n"
        "        return df.assign(score=1.0)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="build_market_features"):
        load_strategy(str(strategy_path))


def test_basic_template_exposes_market_rank_feature_builder() -> None:
    strategy = load_strategy("strategies.templates.template")
    df = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=80),
            "stock_code": ["000001.SZ"] * 80,
            "open": [10.0] * 80,
            "high": [11.0] * 80,
            "low": [9.0] * 80,
            "close": [10.0 + i * 0.1 for i in range(80)],
            "volume": [1000.0] * 80,
        }
    )

    signals = strategy.trade_function(df)
    features = strategy.build_market_features(df)

    assert strategy.STRATEGY_META["use_market_rank"] is False
    assert "score" in signals.columns
    assert features.columns.tolist() == ["trade_date", "stock_code", "score"]
    assert len(features) == len(df)


def test_load_strategy_rejects_board_timing_without_build_board_time_ok(tmp_path: Path) -> None:
    strategy_path = tmp_path / "missing_build_board_time_ok.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.base import BaseStrategy\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = {\n"
        "        'sort_spec': ['-score'],\n"
        "        'portfolio_num_j': 1,\n"
        "        'portfolio_num_i': 1,\n"
        "        'use_board_timing': True,\n"
        "        'require_board_member': True,\n"
        "    }\n\n"
        "    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:\n"
        "        return df.assign(score=1.0)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="build_board_time_ok"):
        load_strategy(str(strategy_path))


def test_load_strategy_rejects_all_board_timing_without_member_filter(tmp_path: Path) -> None:
    strategy_path = tmp_path / "unsafe_all_board_timing.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.base import BaseStrategy\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = {\n"
        "        'sort_spec': ['-score'],\n"
        "        'portfolio_num_j': 1,\n"
        "        'portfolio_num_i': 1,\n"
        "        'use_board_timing': True,\n"
        "        'board_index_codes': [],\n"
        "        'require_board_member': False,\n"
        "    }\n\n"
        "    def build_board_time_ok(self, board_code: str) -> pd.DataFrame:\n"
        "        return pd.DataFrame({'trade_date': pd.to_datetime(['2024-01-02']), 'board_time_ok': [True]})\n\n"
        "    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:\n"
        "        return df.assign(score=1.0)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="board_index_codes"):
        load_strategy(str(strategy_path))


def test_load_strategy_does_not_execute_trade_function_during_contract_validation(tmp_path: Path) -> None:
    strategy_path = tmp_path / "no_behavior_validation_during_load.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.base import BaseStrategy\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = {\n"
        "        'sort_spec': ['-score'],\n"
        "        'portfolio_num_j': 1,\n"
        "        'portfolio_num_i': 1,\n"
        "    }\n\n"
        "    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:\n"
        "        raise RuntimeError('trade_function should not run during load')\n",
        encoding="utf-8",
    )

    strategy = load_strategy(str(strategy_path))

    with pytest.raises(RuntimeError, match="should not run during load"):
        strategy.trade_function(pd.DataFrame())
