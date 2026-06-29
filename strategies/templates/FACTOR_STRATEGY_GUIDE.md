# 因子类策略扩展说明

## 已完成

### 1. 因子策略模板
- **文件**：`strategies/templates/factor_template.py`
- **核心**：通过 `factor_value` 排序持续持有TopN
- **关键配置**：`use_market_features=True`（启用市场特征预计算/注入层）

### 2. 示例策略
- **文件**：`strategies/example_momentum_factor.py`
- **因子**：20日动量因子（pct_change(20)）
- **处理**：去极值 + 标准化

### 3. 文档
- **文件**：`strategies/templates/README.md`
- **内容**：规则策略 vs 因子策略对比

## 使用方法

### 创建新因子策略
```powershell
# 1. 复制模板
Copy-Item strategies/templates/factor_template.py strategy_library/generated/my_factor.py

# 2. 编辑因子计算（只改 _add_factor_features）
# 例如：动量、反转、波动率、多因子组合

# 3. 验证
python tools/strategy_static_check.py strategy_library/generated/my_factor.py

# 4. 最小 smoke
python tools/strategy_backtest_smoke.py strategy_library.generated.my_factor --no-web

# 5. AI 目标窗口回测
python tools/agent_strategy_backtest.py `
  --module strategy_library.generated.my_factor `
  --start-time 20240101 `
  --end-time 20260626 `
  --panel-source parquet `
  --n-jobs auto
```

AI 候选策略默认只写入 `strategy_library/generated/`。不要为单次搜索创建 `config.ini.ini`，不要修改 `config/config.ini` 或 `config/config.local.ini`，不要通过 override 传 MySQL 密码、token 或 secret。`main.py` 仍可由人工直接运行完整项目，但不是 AI 单候选迭代的默认入口。

## 因子策略关键点

### 必需配置
```python
STRATEGY_META = {
    "use_market_features": True,  # 启用市场特征预计算/注入层
    "market_rank_specs": [
        {
            "feature_col": "factor_value",
            "rank_col": "factor_rank",
            "pct_col": "factor_pct_rank",
            "count_col": "factor_rank_count",
            "ascending": False,
        },
    ],
    "sort_spec": ["+factor_rank", "-factor_value"],
}

STRATEGY_SEMANTICS = {
    "strategy_type": "factor",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
}

STRATEGY_DESCRIPTION = {
    "entry": "所有具有有效因子值的股票进入候选池。",
    "exit": "由 TopN 轮动调仓移出弱势候选。",
    "ranking": "按 factor_rank 升序、factor_value 降序参与 TopN 轮动。",
}

STRATEGY_LIMITS = {
    "max_indicators": 20,
    "max_conditions": 6,
    "max_rolling_window": 250,
}
```

### 核心逻辑
```python
def build_strategy_signals(df):
    df = _add_factor_features(df)
    buy_cond = df["factor_value"].notna()  # 允许所有有效因子进入候选
    sell_cond = pd.Series(False, ...)      # 不主动卖出
    return buy_cond, sell_cond, df
```

### 调仓机制
- `build_market_features()` 生成 `factor_value`
- 框架按 `market_rank_specs` 生成 `factor_rank/factor_pct_rank/factor_rank_count`
- 引擎每期按 `sort_spec` 选出排名靠前的 TopN 股票
- 不在TopN的自动卖出
- 新进TopN的自动买入
- 无需显式买卖条件

## 常见因子示例

### 动量因子
```python
df["factor_value"] = df["close"].pct_change(20)
```

### 反转因子
```python
df["factor_value"] = -df["close"].pct_change(5)
```

### 波动率因子
```python
df["ret"] = df["close"].pct_change(1)
df["factor_value"] = -df["ret"].rolling(20).std()
```

### 多因子组合
```python
df["mom"] = df["close"].pct_change(20)
df["vol_ratio"] = df["volume"] / df["volume"].rolling(20).mean()
df["factor_value"] = 0.6 * zscore(df["mom"]) + 0.4 * zscore(df["vol_ratio"])
```

## 与规则策略对比

| 特性 | 规则策略 | 因子策略 |
|------|---------|---------|
| 信号类型 | 显式买卖条件 | 因子值排序 |
| 调仓方式 | 条件触发 | 定期重排TopN |
| 全市场排序 | 可选 | 必需 |
| 核心编辑 | `build_strategy_signals` | `_add_factor_features` |
| 择时 | 常用 | 较少 |
| 典型应用 | 趋势跟踪、突破 | 多因子选股 |

## 验证

✅ 静态检查通过  
✅ 回测执行正常  
✅ 全市场排序正常  
✅ TopN调仓逻辑正确
