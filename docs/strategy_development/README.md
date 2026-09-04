# 策略开发指南

## 开发路径决策树

```
你有正式的研究假设吗？
├─ 是 → 使用 Codex agent 工作流
│  └─ 见: docs/agent/CODEX_ONLY_WORKFLOW.md
│
└─ 否 → 手动开发
   └─ 继续往下看
```

---

## Profile 选择

### Rule-based Profile（规则型）

**何时使用：**
- 信号逻辑是确定性的
- 入场/出场规则可以表达为布尔条件
- 不需要因子计算

**示例：** 动量交叉、突破策略

**模板：** `strategies/templates/iterative_template.py`（默认支持 rule 路径）

**特点：**
- 完整 panel DataFrame
- 按股票分组的滚动/移位操作
- 返回 `buy_cond` / `sell_cond` 布尔 Series

---

### Factor Profile（因子型）

**何时使用：**
- 策略需要横截面因子计算
- 基于属性对标的进行排名或打分
- 因子驱动的组合构建

**示例：** 价值因子、质量因子、横截面动量

**模板：** `strategies/templates/iterative_template.py`（默认支持 factor 路径）

**特点：**
- 计算因子值
- 横截面排名/百分位
- 使用 `sort_spec` 列进行 TopN 选择

---

### Panel Profile（面板型）

**何时使用：**
- 需要完整 panel 访问进行复杂逻辑
- 时序和横截面操作都需要
- 自定义聚合或滚动计算
- 全市场向量化能力明显有益时

**示例：** 市场状态检测、相关性策略

**模板：** `strategies/templates/iterative_template.py`（专家路径）

**特点：**
- 直接实现 `compute_features(PanelView)` → `FeatureBatch`
- 全市场数组原生操作
- 需要更深入了解框架

---

## 开发工作流

### 1. 选择模板

查看 `strategies/templates/README.md` 了解模板描述。

**默认起点：**
```powershell
cp strategies/templates/iterative_template.py strategies/my_strategy.py
```

### 2. 实现策略

按 `strategies/API.md` 实现必需方法：

**Rule/Factor 路径（推荐）：**
```python
def compute_signals(self, panel: pd.DataFrame, ctx: Context) -> SignalBatch:
    # 1. 排序确保时序操作正确
    panel = panel.sort_values(['stock_code', 'trade_date'])
    
    # 2. 计算特征（股票级别）
    panel['ma5'] = panel.groupby('stock_code')['close'].transform(
        lambda x: x.rolling(5).mean()
    )
    
    # 3. 生成信号
    buy_cond = panel['close'] > panel['ma5']
    sell_cond = panel['close'] < panel['ma5']
    
    # 4. 排序列（可选，用于 TopN）
    panel['sort_spec'] = panel['ma5']
    
    return SignalBatch(
        buy_cond=buy_cond,
        sell_cond=sell_cond,
        sort_spec=panel[['sort_spec']]
    )
```

**Panel 路径（专家）：**
```python
def compute_features(self, panel: PanelView) -> FeatureBatch:
    # 直接操作全市场数组
    close = panel.get_column('close')  # shape: (dates, stocks)
    ma5 = np.mean(close[-5:], axis=0)
    return FeatureBatch(features={'ma5': ma5})
```

### 3. 验证合同

```powershell
python tools/llm_authoring_gate.py
```

### 4. 回测

```powershell
python tools/codex_strategy.py backtest --name my_strategy --start 2020-01-01 --end 2024-12-31
```

### 5. 评估

查看生成的报告：
```powershell
cat output/backtests/my_strategy/summary.json
```

**关键指标：**
- `total_return` - 总收益率
- `sharpe_ratio` - 夏普比率
- `max_drawdown` - 最大回撤
- `win_rate` - 胜率

---

## 常见陷阱

### 1. Profile 选择错误

**错误：** 简单规则用 factor profile（开销大）
```python
# 不需要 factor profile
buy_cond = df['close'] > df['open']  # 简单布尔条件
```

**错误：** 横截面逻辑用 rule profile（行不通）
```python
# 需要 factor profile 或 market_rank capability
df['rank'] = df.groupby('trade_date')['return'].rank()  # 横截面排名
```

### 2. 前视偏差

**错误：** 使用未来数据
```python
# 错误：使用当日收盘价生成当日信号
buy_cond = df['close'] > df['open']  # T 日收盘价在 T 日开盘时不可知

# 正确：使用前一日数据
df['prev_close'] = df.groupby('stock_code')['close'].shift(1)
buy_cond = df['open'] > df['prev_close']
```

### 3. 忽略 API 合同

**错误：** 方法签名不正确
```python
# 错误
def compute_signals(self, data):  # 缺少 ctx 参数
    ...

# 正确
def compute_signals(self, panel: pd.DataFrame, ctx: Context) -> SignalBatch:
    ...
```

**错误：** 返回类型错误
```python
# 错误
return buy_cond, sell_cond  # 返回 tuple

# 正确
return SignalBatch(buy_cond=buy_cond, sell_cond=sell_cond)
```

### 4. 未排序就做时序操作

**错误：**
```python
# 未排序
df['ma5'] = df.groupby('stock_code')['close'].rolling(5).mean()
```

**正确：**
```python
# 先排序
df = df.sort_values(['stock_code', 'trade_date'])
df['ma5'] = df.groupby('stock_code')['close'].transform(
    lambda x: x.rolling(5).mean()
)
```

---

## 能力选择

### 何时查询 capabilities

**不需要查询：**
- 普通 OHLCV 策略
- 简单技术指标（MA、RSI、MACD）

**需要查询：**
- 可选市场特征（市场宽度、行业轮动）
- 择时能力（指数择时、板块择时）
- 额外数据字段（财务数据、换手率）
- 风控能力（动态仓位、止损）

### 查询方法

```powershell
# 查看所有能力
python tools/codex_strategy.py capabilities

# 查看可用字段
python tools/codex_strategy.py fields
```

### 常用能力

见 `strategies/authoring/recipes/capability_selection.md`：

- `time_series_rules` - 股票级历史数据
- `market_rank` - 横截面排名/百分位
- `market_breadth` - 日期聚合（sum/mean/median/count）
- `index_timing` - 按指数信号阻止新买入
- `board_timing` - 按板块信号阻止新买入
- `panel` - 全市场向量化（专家路径）

---

## 示例策略

### 示例 1：简单动量策略（Rule 路径）

```python
class SimpleMomentum(StrategyBase):
    def __init__(self):
        super().__init__(
            execution_mode='panel',
            required_fields=['close']
        )
    
    def compute_signals(self, panel: pd.DataFrame, ctx: Context) -> SignalBatch:
        panel = panel.sort_values(['stock_code', 'trade_date'])
        
        # 20 日收益率
        panel['ret20'] = panel.groupby('stock_code')['close'].pct_change(20)
        
        # 信号：买入收益率前 30%，卖出后 30%
        buy_cond = panel['ret20'] > panel.groupby('trade_date')['ret20'].transform(
            lambda x: x.quantile(0.7)
        )
        sell_cond = panel['ret20'] < panel.groupby('trade_date')['ret20'].transform(
            lambda x: x.quantile(0.3)
        )
        
        return SignalBatch(buy_cond=buy_cond, sell_cond=sell_cond)
```

### 示例 2：因子组合策略（Factor 路径）

```python
class MultiFactorStrategy(StrategyBase):
    def __init__(self):
        super().__init__(
            execution_mode='panel',
            required_fields=['close', 'volume', 'market_cap']
        )
    
    def compute_signals(self, panel: pd.DataFrame, ctx: Context) -> SignalBatch:
        panel = panel.sort_values(['stock_code', 'trade_date'])
        
        # 因子 1：动量
        panel['momentum'] = panel.groupby('stock_code')['close'].pct_change(20)
        
        # 因子 2：流动性
        panel['liquidity'] = panel['volume'] * panel['close']
        
        # 综合得分（标准化后加权）
        for col in ['momentum', 'liquidity']:
            panel[f'{col}_zscore'] = panel.groupby('trade_date')[col].transform(
                lambda x: (x - x.mean()) / x.std()
            )
        
        panel['score'] = (
            0.6 * panel['momentum_zscore'] + 
            0.4 * panel['liquidity_zscore']
        )
        
        # 买入得分前 10%
        buy_cond = panel['score'] > panel.groupby('trade_date')['score'].transform(
            lambda x: x.quantile(0.9)
        )
        sell_cond = panel['score'] < panel.groupby('trade_date')['score'].transform(
            lambda x: x.quantile(0.5)
        )
        
        return SignalBatch(
            buy_cond=buy_cond,
            sell_cond=sell_cond,
            sort_spec=panel[['score']]
        )
```

---

## 验证策略

查看 `strategy_library/validated/` 中的完整示例。

---

## API 参考

完整 API 文档：`strategies/API.md`

**关键合同：**
- 三阶段列所有权（作者 → 框架 → 最终）
- Panel 必须保留输入键/行序/OHLCV
- 返回对齐的 `SignalBatch`
- 永远不要写 `direction`, `buy_signal*`, `sell_signal*`

---

## Agent 工作流

对于研究驱动的策略生成，见 `docs/agent/CODEX_ONLY_WORKFLOW.md`。

**默认单策略迭代：**
1. 固定回测条件
2. 持续修改同一个 `strategy_library/generated/<name>.py`
3. 运行 `python tools/codex_strategy.py backtest ...`
4. 读 `summary.json` 分类：invalid=修复 / unmet=继续 / passed=停止

---

## 相关资源

- **API 参考：** `strategies/API.md`
- **模板说明：** `strategies/templates/README.md`
- **常见失败：** `strategies/authoring/recipes/common_failures.md`
- **数据字段：** `strategies/authoring/recipes/data_fields.md`
- **能力选择：** `strategies/authoring/recipes/capability_selection.md`
- **信号生命周期：** `strategies/authoring/recipes/signal_lifecycle.md`
- **Agent 工作流：** `docs/agent/CODEX_ONLY_WORKFLOW.md`
