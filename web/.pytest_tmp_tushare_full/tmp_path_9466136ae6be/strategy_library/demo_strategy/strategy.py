import pandas as pd
STRATEGY_META = {'use_index_timing': True}
def build_time_ok(stock_code):
    return pd.DataFrame({
        'trade_date': ['2023-12-29', '2024-01-02', '2024-01-03', '2024-01-04', '2024-01-05'],
        'time_ok': [True, True, False, False, True],
    })