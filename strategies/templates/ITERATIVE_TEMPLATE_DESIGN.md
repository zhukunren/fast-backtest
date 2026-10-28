# Iterative Strategy Template

`iterative_template.py` 是普通 TopN 策略的唯一默认起点。`curve` / `assess` 的默认作者接口都按完整 panel
执行：策略作者实现因果特征、买卖意图和候选优先级，batch helper 负责一次性投影为
panel-native 数组，框架负责最终信号。作者可以自由增加确定性指标、公式、函数、类和 `strategies.api` 公共调用；没有
editable zone、指标数量、代码体积或复杂度上限。

本文件解释默认模板的组织方式。完整能力见 `FRAMEWORK_CAPABILITIES.md`，按选定能力查阅
`CAPABILITY_WIRING.md` 的独立接线。`capability_showcase.py` 保留为可选组合回归参考，无需生成前
预读完整公式。指标、横截面处理、市场状态与择时按假设和实际输入选择，能力顺序和骨架默认值不表达
方法偏好；市场状态不必成为统一买入开关。本地与 Web 共用这些原则，固定条件、同策略迭代、达标即停。

## 默认 rule/factor 路径

```python
STRATEGY_META = {
    "execution_mode": "panel",
    "feature_scope": "stock",
    "sort_spec": ["-candidate_priority"],
}

def build_strategy_signals(df: pd.DataFrame):
    # df 是完整 panel；公式必须先按 stock_code/trade_date 稳定排序。
    # rolling/shift/pct_change 通过 df.groupby("stock_code", sort=False) 计算。
    out = df.copy()
    buy_cond = pd.Series(False, index=out.index, dtype=bool)
    sell_cond = pd.Series(False, index=out.index, dtype=bool)
    out["candidate_priority"] = 0.0
    return buy_cond, sell_cond, out
```

普通策略只修改作者 hook，不复制 wrapper、guardrail、交易状态机或组合逻辑。需要 market
rank/breadth 时，同一个完整 panel 公式产生声明的源列。框架取得完整市场
位置视图后计算
同日排名或聚合。

`feature_scope="stock"` 允许大 panel 在股票边界切分 feature 阶段；市场注入、横截面变换、信号、组合和
净值仍在完整 panel/交易日顺序中执行。若 feature 本身需要跨股票状态，应改为
`feature_scope="cross_section"`，并接受顺序执行和完整 panel 验证。两种 scope 的选择规则和多核边界
见 `FRAMEWORK_CAPABILITIES.md`。

自定义横截面使用同一 feature hook，在 `feature_scope="cross_section"` 下产生自有逐行列，
不受内置横截面操作限制，也不要求额外 market specs/passthrough。样本资格掩码须从外层 PanelView
按需传入 DataFrame 公式；因果性、原行回填、图依赖与资源边界见 `CAPABILITY_WIRING.md` 的对应小节。

## 专家 full-panel 路径

只有策略确实需要整市场向量化或跨股票计算时，才使用
`python tools/codex_strategy.py scaffold --profile panel --runtime v1 ...` 并直接实现：

```python
def compute_features(panel: PanelView) -> FeatureBatch:
    # 每个输出数组与 sealed panel 等长；所有市场 source 列也在这里生成。
    return FeatureBatch(columns={"score": np.zeros(panel.row_count, dtype=float)})

def compute_signals(panel: PanelView) -> SignalBatch:
    return SignalBatch(
        buy_raw=np.zeros(panel.row_count, dtype=bool),
        sell_raw=np.zeros(panel.row_count, dtype=bool),
        columns={"score": panel.column("score").copy()},
    )
```

直接 full-panel hooks 必须返回与 panel 行位置对齐的数组，不得覆盖键和 OHLCV。所有
`shift`、`rolling`、`pct_change` 使用 stock id 或 stock_code 分组保持股票内日期顺序。成交、持仓、
现金、费用、涨跌停、T+1、TopN、风险和 NAV 由引擎处理。

需要单票运行时，显式改为 `execution_mode="single"` 并提供 `build_single_signals(frame)`；
它不是 panel 模式的隐式回退。`fixed_rebalance` 只读取声明式目标权重配置；当前 V1 不调用策略
`build_target_weights()` hook。

## 动态目标权重路径

动态权重不是把 `iterative_template.py` 的 buy/sell 信号改成权重列。它使用同一个
`execution_mode="panel"`，但 `portfolio_construction.mode="target_weight"`，只实现
`compute_features()`，不实现 `compute_signals()`，也不声明 `sort_spec`、`top_n` 或
`portfolio_num_j/i`。它由 `portfolio.engine=target_weight` 的 `curve` 或 `assess` 运行，严格在收盘后决策、
下一官方交易日开盘处理买卖，并由引擎处理 T+1、现金、成交约束、目标替换和 next-session retry。
`curve` 投影账户净值曲线；`assess` 从实际 broker fills 和标记账户账本生成交易段评估。

动态策略必须从 capability/scaffold 入口创建，并以可执行 reference 核对，而不是手动拼接普通模板：

```powershell
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode curve --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --runtime v1 --portfolio-engine target_weight --run-mode curve --capability target_weight_decision
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode assess --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --runtime v1 --portfolio-engine target_weight --run-mode assess --capability target_weight_decision
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20250102 --end-time 20250331 --target-weight-assess --override portfolio.max_single_position_pct=0.3
```

内置 `equal_weight`、`score_weight` 和 `inverse_volatility` 分配消费 feature 输出；仅 custom allocation
实现 `build_target_weights(context)`。它返回股票代码到绝对账户权重的映射；`{}` 表示清仓目标，`None`
表示维持上一个目标/重试状态。`TargetWeightContext` 是只读账户快照，策略不能实现持仓、现金、撮合或费用
状态机。参考实现是 `strategy_library.generated.target_weight_reference`。

其他 portfolio engine、盘中或盘后固定价执行、risk overlays、position policy、PIT/reference、index/board
timing、grouping 和普通 signal hooks 都不属于该动态合同，并会 fail closed。Web catalog 的
`target_weight_reference` adapter 仍只支持 curve；CLI/programmatic assess 不会为它增加 Web assess 路径。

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
