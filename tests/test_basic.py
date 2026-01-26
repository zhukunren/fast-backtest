"""
测试脚本 - 验证回测系统
"""
import os
import sys
from pathlib import Path

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 设置测试环境
os.environ['FAST_PIPELINE'] = '1'

def test_imports():
    """测试模块导入"""
    print("1. Testing imports...")
    from config import get_config
    from core import get_strategy_spec, set_strategy_module, clear_memory_outputs
    from core import global_store as GS
    from data import read_ohlcv_from_mysql, get_all_stocks, select_time
    from strategies import load_strategy, BaseStrategy
    from backtest import backtest_all_stocks, run_portfolio_backtest
    print("   All imports OK!")
    return True


def test_config():
    """测试配置加载"""
    print("2. Testing config...")
    from config import get_config
    cfg = get_config()
    assert cfg.backtest.start_time, "start_time should not be empty"
    assert cfg.backtest.end_time, "end_time should not be empty"
    print(f"   Config: {cfg.backtest.start_time} ~ {cfg.backtest.end_time}")
    print("   Config OK!")
    return True


def test_strategy_loading():
    """测试策略加载"""
    print("3. Testing strategy loading...")
    from config import get_config
    from strategies import load_strategy
    from core import set_strategy_module, get_strategy_spec

    cfg = get_config()
    strategy = load_strategy(cfg.strategy.module)
    set_strategy_module(strategy)
    spec = get_strategy_spec()

    assert spec.top_n > 0, "top_n should be positive"
    print(f"   Strategy: TopN={spec.top_n}, sort={spec.sort_spec}")
    print("   Strategy loading OK!")
    return True


def test_data_loading():
    """测试数据加载"""
    print("4. Testing data loading...")
    from data import read_ohlcv_from_mysql

    try:
        df = read_ohlcv_from_mysql('300001.SZ', 'stock', start_date='20240101', end_date='20240301')
        assert not df.empty, "DataFrame should not be empty"
        assert 'close' in df.columns, "Should have 'close' column"
        print(f"   Data loaded: {len(df)} rows")
        print("   Data loading OK!")
        return True
    except Exception as e:
        print(f"   Data loading failed (may need DB): {e}")
        return False


def test_trade_function():
    """测试交易策略函数"""
    print("5. Testing trade function...")
    from config import get_config
    from data import read_ohlcv_from_mysql
    from strategies import load_strategy
    from core import set_strategy_module

    try:
        cfg = get_config()
        strategy = load_strategy(cfg.strategy.module)
        set_strategy_module(strategy)
        df = read_ohlcv_from_mysql('300001.SZ', 'stock', start_date='20230101', end_date='20231231')
        df_result = strategy.trade_function(df)

        assert 'direction' in df_result.columns, "Should have 'direction' column"
        assert 'BUY_SIGNAL_RAW' in df_result.columns, "Should have 'BUY_SIGNAL_RAW' column"
        assert 'SELL_SIGNAL_RAW' in df_result.columns, "Should have 'SELL_SIGNAL_RAW' column"
        assert 'score' in df_result.columns, "Should have 'score' column"

        buy_count = (df_result['direction'] == 'buy').sum()
        sell_count = (df_result['direction'] == 'sell').sum()
        print(f"   Trade signals: buy={buy_count}, sell={sell_count}")
        print("   Trade function OK!")
        return True
    except Exception as e:
        print(f"   Trade function test failed: {e}")
        return False


def main():
    print("=" * 60)
    print("全市场回测系统 - 重构版测试")
    print("=" * 60)

    results = []
    results.append(("Imports", test_imports()))
    results.append(("Config", test_config()))
    results.append(("Strategy", test_strategy_loading()))
    results.append(("Data", test_data_loading()))
    results.append(("Trade Function", test_trade_function()))

    print("\n" + "=" * 60)
    print("测试结果:")
    print("=" * 60)

    passed = 0
    for name, result in results:
        status = "PASS" if result else "FAIL"
        print(f"  {name}: {status}")
        if result:
            passed += 1

    print(f"\n总计: {passed}/{len(results)} 测试通过")
    print("=" * 60)

    return passed == len(results)


if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)
