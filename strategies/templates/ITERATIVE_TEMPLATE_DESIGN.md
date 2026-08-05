# Iterative Strategy Template

`iterative_template.py` 是唯一默认策略起点。`curve` / `assess` 最终按 panel 执行，但默认作者
接口是单票 frame：策略作者实现因果特征、买卖意图和候选优先级，`TemplateRuntime` 负责组装完整
panel 入口和标准信号。作者可以自由增加指标、函数、类、模型和 `strategies.api` 公共调用；没有
editable zone、指标数量、代码体积或复杂度上限。

## 默认 rule/factor 路径

```python
STRATEGY_META = {
    "execution_mode": "panel",
    "sort_spec": ["-candidate_priority"],
}

def build_strategy_signals(df: pd.DataFrame):
    # df 是 runtime 已按 trade_date 稳定排序的单只股票 frame。
    out = df.copy()
    buy_cond = pd.Series(False, index=out.index, dtype=bool)
    sell_cond = pd.Series(False, index=out.index, dtype=bool)
    out["candidate_priority"] = 0.0
    return buy_cond, sell_cond, out
```

普通策略只修改作者 hook，不复制 wrapper、guardrail、交易状态机或组合逻辑。需要 market
rank/breadth 时，默认模板在单票 `build_panel_feature_sources()` 中产生声明的源列；scaffold 的
rule/factor 结构会提供 `market_feature_sources()` 辅助函数和固定 wrapper。框架拼接完整市场后计算
同日排名或聚合。

## 专家 full-panel 路径

只有策略确实需要整市场向量化或跨股票计算时，才使用
`python tools/codex_strategy.py scaffold --profile panel --runtime v1 ...` 并直接实现：

```python
def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    # 保持输入键、行数、行序和 OHLCV；所有市场 source 列也在这里生成。
    return panel.copy()

def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    buy = pd.Series(False, index=panel.index, dtype=bool)
    sell = pd.Series(False, index=panel.index)
    return finalize_signals(panel.copy(), buy, sell)
```

直接 full-panel hooks 必须保持 `trade_date`、`stock_code`、行数、行序和原始 OHLCV。所有
`shift`、`rolling`、`pct_change` 计算前按 `stock_code`、`trade_date` 稳定排序，并在返回时恢复
输入键序。成交、持仓、现金、费用、涨跌停、T+1、TopN、风险和 NAV 由引擎处理。

需要单票运行时，显式改为 `execution_mode="single"` 并提供 `build_single_signals(frame)`；
它不是 panel 模式的隐式回退。`fixed_rebalance` 只读取声明式目标权重配置；当前 V1 不调用策略
`build_target_weights()` hook。

`template.py`、`factor_template.py` 和 `examples/` 都是 `REFERENCE_ONLY` 公式型参考。不要把其中
的公式、固定日期或章节边界当作默认策略结构。

## 按需工具

```powershell
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
```

普通 OHLCV 策略无需先运行这些命令。`capabilities` 的 runtime 状态用于区分“合同已定义”和
“标准 V1 可执行”；`fields --configured` 显示当前配置请求的行情列，不承诺底层数据每行都非空。

## Iteration Loop

固定日期、数据、股票池、引擎、费用和指标口径，反复运行同一个 backtest 命令。先读取
`summary.json`；运行无效就修复同一个文件，有效但未达标就继续，所有目标达标后立即停止。
