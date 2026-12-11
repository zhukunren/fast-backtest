import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue import positions as nvp
from backtest.netvalue.positions import add_position_and_returns_close, add_position_and_returns_close_jit
from core.constants import DIRECTION_BUY, DIRECTION_SELL
from core.exceptions import ConfigurationError
from tests.support.broker_fixtures import make_execution_policy_cfg as _arithmetic_cfg

pytestmark = pytest.mark.unit


def _make_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": [
                "2024-01-02",
                "2024-01-03",
                "2024-01-04",
                "2024-01-05",
                "2024-01-08",
                "2024-01-09",
                "2024-01-10",
            ],
            "stock_code": ["AAA.SZ"] * 7,
            "open": [10.0, 11.0, 10.5, 12.0, 11.0, 10.8, 11.2],
            "close": [10.2, 11.5, 10.0, 11.8, 10.7, 11.0, 11.3],
            "direction": [DIRECTION_BUY.upper(), "", DIRECTION_SELL.upper(), DIRECTION_BUY, "", DIRECTION_SELL, ""],
        }
    )


def _assert_allclose(a: np.ndarray, b: np.ndarray, name: str) -> None:
    if not np.allclose(a, b, rtol=1e-10, atol=1e-12, equal_nan=True):
        raise AssertionError(f"{name} mismatch: {a} vs {b}")


def _assert_matching_outputs(out_py: pd.DataFrame, out_jit: pd.DataFrame) -> None:
    if len(out_py) != len(out_jit):
        raise AssertionError(f"length mismatch: {len(out_py)} vs {len(out_jit)}")

    _assert_allclose(out_py["position"].to_numpy(), out_jit["position"].to_numpy(), "position")
    _assert_allclose(out_py["buy_price"].to_numpy(), out_jit["buy_price"].to_numpy(), "buy_price")
    _assert_allclose(out_py["sell_price"].to_numpy(), out_jit["sell_price"].to_numpy(), "sell_price")
    _assert_allclose(out_py["daily_return"].to_numpy(), out_jit["daily_return"].to_numpy(), "daily_return")
    _assert_allclose(out_py["net_value"].to_numpy(), out_jit["net_value"].to_numpy(), "net_value")
    _assert_allclose(out_py["trade_return"].to_numpy(), out_jit["trade_return"].to_numpy(), "trade_return")

    dir_py = out_py["direction"].astype(str).tolist()
    dir_jit = out_jit["direction"].astype(str).tolist()
    if dir_py != dir_jit:
        raise AssertionError(f"direction mismatch: {dir_py} vs {dir_jit}")


def test_net_value_positions_close_jit_matches_python_when_numba_available() -> None:
    runtime = nvp.create_net_value_runtime()
    if nvp._get_close_return_jit(runtime=runtime) is None:
        pytest.skip("numba unavailable")

    cfg = _arithmetic_cfg()
    policy = type("Policy", (), {"sell_timing": "signal_close", "allow_intraday": False})()
    out_py = add_position_and_returns_close(_make_df(), execution_policy=policy, apply_costs=False, cfg=cfg)
    out_jit = add_position_and_returns_close_jit(_make_df(), allow_intraday=False, runtime=runtime, cfg=cfg)

    _assert_matching_outputs(out_py, out_jit)


def test_net_value_positions_close_jit_invokes_dedicated_kernel(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool]] = []

    def compiled(
        open_arr: np.ndarray, close_arr: np.ndarray, entry_arr: np.ndarray, exit_arr: np.ndarray, allow_intraday: bool
    ):
        calls.append((open_arr, close_arr, entry_arr, exit_arr, allow_intraday))
        n = len(open_arr)
        return (
            np.full(n, 7, dtype=np.int8),
            np.full(n, 11.0, dtype="float64"),
            np.full(n, 12.0, dtype="float64"),
            np.full(n, 0.01, dtype="float64"),
            np.full(n, 0.02, dtype="float64"),
            np.linspace(1.01, 1.01 + 0.01 * (n - 1), n),
        )

    monkeypatch.setattr(nvp, "_get_close_return_jit", lambda *, runtime=None: compiled)

    out = add_position_and_returns_close_jit(_make_df(), allow_intraday=False, cfg=_arithmetic_cfg())

    assert len(calls) == 1
    _, _, entry_arr, exit_arr, allow_intraday = calls[0]
    assert entry_arr.tolist() == [False, True, False, False, True, False, False]
    assert exit_arr.tolist() == [False, False, True, False, False, True, False]
    assert not allow_intraday
    assert out["position"].tolist() == [7] * len(out)
    assert out["daily_return"].tolist() == pytest.approx([0.01] * len(out))
    assert out["net_value"].tolist() == pytest.approx(np.linspace(1.01, 1.07, len(out)).tolist())


@pytest.mark.parametrize("open_dtype", ["float64", "float32", "Float64"])
def test_net_value_positions_close_jit_uses_python_path_for_pending_open_exit(
    monkeypatch: pytest.MonkeyPatch, open_dtype: str
) -> None:
    def compiled(*_args, **_kwargs):
        raise AssertionError("pending open exits must not use the close-only JIT kernel")

    monkeypatch.setattr(nvp, "_get_close_return_jit", lambda *, runtime=None: compiled)
    frame = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-01", periods=4, freq="D"),
            "open": [10.0, 10.0, 11.0, 13.0],
            "close": [10.0, 10.0, 0.0, 12.0],
            "direction": [DIRECTION_BUY, "", DIRECTION_SELL, ""],
        }
    )

    frame["open"] = frame["open"].astype(open_dtype)
    out = add_position_and_returns_close_jit(frame, allow_intraday=False, cfg=_arithmetic_cfg())
    assert out["buy_price"].dtype == np.dtype("float64")

    assert out["position"].tolist() == [0, 1, 1, 0]
    assert pd.isna(out["sell_price"].iloc[2])
    assert out["sell_price"].iloc[3] == pytest.approx(13.0)


def test_legacy_jit_requires_explicit_constraint_configuration():
    with pytest.raises(ConfigurationError, match="cfg"):
        add_position_and_returns_close_jit(_make_df())
