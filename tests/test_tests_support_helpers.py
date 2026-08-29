from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support import build_price_frame, temporary_env, write_local_market_dataset
from tests_support import env as env_helpers


pytestmark = pytest.mark.unit


def test_temporary_env_sets_and_restores_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    reload_calls: list[str] = []
    monkeypatch.setattr(env_helpers, "_reload_config_cache", lambda: reload_calls.append("reload"))
    monkeypatch.setenv("TEST_SUPPORT_EXISTING", "before")
    monkeypatch.delenv("TEST_SUPPORT_NEW", raising=False)
    monkeypatch.setenv("TEST_SUPPORT_CLEAR", "clear_me")

    with temporary_env(
        {
            "TEST_SUPPORT_EXISTING": "after",
            "TEST_SUPPORT_NEW": "created",
            "TEST_SUPPORT_CLEAR": "",
        }
    ):
        assert os.environ["TEST_SUPPORT_EXISTING"] == "after"
        assert os.environ["TEST_SUPPORT_NEW"] == "created"
        assert "TEST_SUPPORT_CLEAR" not in os.environ

    assert os.environ["TEST_SUPPORT_EXISTING"] == "before"
    assert "TEST_SUPPORT_NEW" not in os.environ
    assert os.environ["TEST_SUPPORT_CLEAR"] == "clear_me"
    assert reload_calls == ["reload", "reload"]


def test_temporary_env_can_skip_config_reload(monkeypatch: pytest.MonkeyPatch) -> None:
    reload_calls: list[str] = []
    monkeypatch.setattr(env_helpers, "_reload_config_cache", lambda: reload_calls.append("reload"))
    monkeypatch.delenv("TEST_SUPPORT_SKIP_RELOAD", raising=False)

    with temporary_env({"TEST_SUPPORT_SKIP_RELOAD": "1"}, reload_config=False):
        assert os.environ["TEST_SUPPORT_SKIP_RELOAD"] == "1"

    assert "TEST_SUPPORT_SKIP_RELOAD" not in os.environ
    assert reload_calls == []


def test_product_environment_isolation_clears_and_restores_owned_values(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    config_dir = repository_root / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "config.ini").write_text(
        "[mysql]\npassword_env = CUSTOM_DB_SECRET\n",
        encoding="utf-8",
    )
    environ = {
        "PATH": "system-path",
        "PORTFOLIO_ENGINE": "broker",
        "WEB_ADMIN_TOKEN": "secret",
        "CUSTOM_DB_SECRET": "database-secret",
        "FAST_PIPELINE": "1",
        "SAMPLE_DATA_DIR": "sample-data",
        "STOCK_BASIC_PATH": "stock-basic.csv",
        "TRADE_CALENDAR_PATH": "trade-calendar.csv",
        "API_MAX_CONCURRENCY": "1",
        "CVSR_SQUEEZE_WINDOW": "99",
        "CQRC_ALLOW_PULL_2026": "1",
    }

    isolation = env_helpers.isolate_product_environment(
        repository_root,
        environ=environ,
    )

    assert environ == {"PATH": "system-path"}
    environ["WEB_HOST"] = "0.0.0.0"
    isolation.restore()
    assert environ == {
        "PATH": "system-path",
        "PORTFOLIO_ENGINE": "broker",
        "WEB_ADMIN_TOKEN": "secret",
        "CUSTOM_DB_SECRET": "database-secret",
        "FAST_PIPELINE": "1",
        "SAMPLE_DATA_DIR": "sample-data",
        "STOCK_BASIC_PATH": "stock-basic.csv",
        "TRADE_CALENDAR_PATH": "trade-calendar.csv",
        "API_MAX_CONCURRENCY": "1",
        "CVSR_SQUEEZE_WINDOW": "99",
        "CQRC_ALLOW_PULL_2026": "1",
    }


def test_write_local_market_dataset_writes_expected_fixture_files(tmp_path: Path) -> None:
    trade_days = pd.to_datetime(["2024-01-02", "2024-01-03"])
    price_a = build_price_frame(
        trade_days,
        stock_code="300001.SZ",
        open_=[10.0, 10.5],
        high=[10.2, 10.7],
        low=[9.8, 10.3],
        close=[10.1, 10.6],
        volume=[1000, 1200],
    )
    price_b = build_price_frame(
        trade_days,
        stock_code="300002.SZ",
        open_=[20.0, 20.5],
        high=[20.2, 20.8],
        low=[19.7, 20.3],
        close=[20.1, 20.6],
        volume=[2000, 2200],
    )

    sample_dir = tmp_path / "tests_support_local_data"
    if sample_dir.exists():
        shutil.rmtree(sample_dir, ignore_errors=True)
    try:
        write_local_market_dataset(
            sample_dir,
            price_frames={
                "300002.SZ": price_b,
                "300001.SZ": price_a,
            },
            stock_rows=[
                {"stock_code": "300001.SZ", "stock_name": "ALPHA"},
                {"stock_code": "300002.SZ", "stock_name": "BETA"},
            ],
        )

        prices_dir = sample_dir / "prices"
        assert prices_dir.is_dir()
        assert (prices_dir / "300001.SZ.csv").is_file()
        assert (prices_dir / "300002.SZ.csv").is_file()

        stock_basic = pd.read_csv(sample_dir / "stock_basic.csv")
        assert stock_basic["stock_code"].tolist() == ["300001.SZ", "300002.SZ"]
        assert not (sample_dir / "trade_calendar.csv").exists()

    finally:
        shutil.rmtree(sample_dir, ignore_errors=True)


def test_build_price_frame_preserves_trade_date_format_and_optional_stock_name() -> None:
    trade_days = pd.to_datetime(["2024-01-02", "2024-01-03"])

    df = build_price_frame(
        trade_days,
        stock_code="300001.SZ",
        stock_name="ALPHA",
        open_=[10.0, 10.5],
        high=[10.2, 10.7],
        low=[9.8, 10.3],
        close=[10.1, 10.6],
        volume=[1000, 1200],
    )

    assert df.columns.tolist() == [
        "trade_date",
        "stock_code",
        "stock_name",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
    assert df["trade_date"].tolist() == ["20240102", "20240103"]
    assert df["stock_name"].tolist() == ["ALPHA", "ALPHA"]
