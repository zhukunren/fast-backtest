from __future__ import annotations

import pandas as pd
import pytest

from backtest.broker.risk_overlay import daily_return_from_net_value

pytestmark = pytest.mark.integration


def test_broker_daily_return_includes_first_net_value_gap() -> None:
    daily_return = daily_return_from_net_value(pd.Series([0.9901, 1.0891]))

    assert float(daily_return.iloc[0]) == pytest.approx(-0.0099)
    assert float(daily_return.iloc[1]) == pytest.approx(1.0891 / 0.9901 - 1.0)
