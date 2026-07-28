# Strategy Templates

策略生产的默认目标是维护一个活动策略文件，并重复执行：

```text
修改同一个策略文件
-> 使用固定条件运行一次 backtest
-> 读取本轮 summary
-> 无效则修复，未达标则继续修改，全部达标则立即停止
```

操作合同以 `.agents/skills/strategy-research/SKILL.md` 为准。普通循环不要求先运行独立
`check`、查询全部 capabilities、创建候选池、记录源码 hash 或进入 promotion。

## 文件角色

- `iterative_template.py`：简洁渐进披露组。初始实现中性、无 Alpha 公式且为 Top1，整个模块可由
  Codex 自由重构。
- `template_legacy_1268.py`：优化后的高上下文组，保留历史文件名用于实验连续性。它最初从
  `d840205:strategies/templates/template.py` 恢复，原始基线有 1,268 个物理行、Git blob 为
  `fe9eb189cb89a2889a956cc64a71bd2760ccb5f0`；当前初始实现包含主动公式且为 Top10，并已校正
  工具、限制、开关和迭代合同。
- `template.py`：当前 rule-first 可运行参考和回归夹具，不是新策略默认公式。
- `factor_template.py`：factor 参考和回归夹具，不是新策略默认公式。
- `runtime.py` / `guardrails.py`：固定框架适配与信号边界；择时统一使用 `strategies.timing`。
- `AI_STRATEGY_CONTRACT.md`：按需深入参考，不是每轮必读上下文。
- `examples/`：显式选择的写法示例，不作为默认生成上下文。
- `../API.md`：策略作者唯一公共 API、合同生命周期、执行阶段和能力边界。
- `../authoring/`：scaffold、capability 和 recipe；只在需要时使用。

## 最小接口

策略的主要工作区是：

```python
def build_strategy_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    ...
    return buy_cond, sell_cond, out
```

- `buy_cond=True` 表示进入买入候选，不表示一定成交。
- `sell_cond=True` 表示请求退出，不表示已经卖出。
- `sort_spec` 引用列只决定同日候选的 TopN 优先级，不表示仓位权重；买入候选行的排序值必须是
  有限实数，`bool`、数字字符串、`NaN` 和正负无穷都会使本轮无效。
- Codex 可以添加任意因果指标、函数、类、模型、导入和项目公开 API 调用。
- 策略必须保持键、行序和原始 OHLCV，并在自定义 `shift`、`rolling`、`pct_change` 前按
  `trade_date` 排序。
- 标准信号、T+1、涨跌停、停牌、现金、持仓、费用、组合风控和 NAV 由框架处理。

## 按需能力

普通 OHLCV 策略不需要预先查询能力注册表。只有确实需要可选路径时，Codex 才读取相应源码或运行：

```powershell
python tools/codex_strategy.py capabilities --id <capability> --json
```

现有可选路径包括：

- 横截面排名和市场宽度：`market_rank_specs`、`market_aggregate_specs` 与
  `build_market_features_hook()`。
- 指数或板块择时：对应 metadata 开关和 timing hook。
- 额外行情字段：同时声明运行加载字段和审计依赖字段。
- 全市场计算：公共 `build_panel_features` / `build_panel_signals` hook。
- 声明式横截面变换、类型化参数、PIT 辅助数据和参考序列：统一从 `strategies.api` 导入。

策略源码只允许依赖 `strategies.api`。声明 `build_panel_signals` 后必须同时提供完整 panel 数据源并
启用 `panel.use_signal_hook`；缺少任一前提都会显式失败，不会退回逐股路径。
声明 PIT 辅助数据或 reference series 同样强制使用完整 panel，并由运行方显式提供
`StrategyDataInputs`，不会忽略缺失输入或降级到无注入路径。

capability registry 是发现入口，不是指标、函数或模型白名单。

## 回测循环

每轮直接运行相同命令，日期、数据、股票池、engine、费用、组合设置和目标口径保持不变：

```powershell
python tools/codex_strategy.py backtest `
  --module strategy_library.generated.<name> `
  --start-time <yyyymmdd> `
  --end-time <yyyymmdd> `
  --n-jobs auto `
  [固定参数]
```

先读取命令返回目录中的 `summary.json`。只有无法确定下一步时，再读取静态详情、阶段、净值、
TopN、交易、持仓或日志。

- compile、import、loader、runtime、因果性、schema、信号归属或行情不变量失败：本轮无效，修复
  同一个文件。
- 回测有效但任一用户指标未达标：继续自由修改同一个文件。
- 回测有效且所有用户指标达标：立即停止并保留当前源码和最终结果。

draft 的 AST 诊断可能不阻断 CLI，但未来数据、保留信号列、schema 或行情不变量 error 仍会使本轮
绩效无效。

## 模板包端到端 A/B

- A 组：`template_legacy_1268.py`，高上下文、主动公式、Top10 的完整模板包。
- B 组：`iterative_template.py`，简洁上下文、中性初始逻辑、Top1 的完整模板包。
- 两组使用同一模型、用户目标、基础 commit、数据、日期、engine、费用、组合参数、工具权限和停止
  条件。
- 每组只维护一个策略文件，达标或达到相同迭代/时间预算后停止。
- 核心结果只记录是否达标、达标迭代数、总耗时、有效/无效回测数、最佳目标差距和最终指标。

由于两组的可执行策略体、`STRATEGY_META`、TopN 和初始行为并不相同，这个实验衡量的是整个模板包
对端到端策略生产的影响，不能把结果归因于上下文长度或渐进披露本身。

要做上下文长度的因果 A/B，必须让两组的可执行策略体、`STRATEGY_META`、初始信号和初始 TopN
完全相同，只改变提供给 Codex 的上下文；模型、用户目标、工具、数据和停止预算仍须固定。当前
`legacy` 文件无需为此重写，因果实验应从一份共同的中性策略体生成两个独立输入。

两个模板都是长期保留的实验资产。单次 A/B 开始后，应固定两份输入的 commit/blob，实验中不再
改模板；模板可以在不同实验批次之间显式升级。原始 1,268 行基线可随时从上述 commit/blob 恢复，
无需把当前高上下文组永久冻结为字节不变。
当前只完成模板合同和工程回归，人工长迭代 A/B 尚未执行；不得把 compile、import、静态检查或
性能 smoke 通过解释为任一模板已经赢得 A/B。

## 正式验证

campaign、promotion 和 sealed validation 是用户明确要求时才进入的独立流程。它们不属于默认策略
生产模板，也不是目标窗口反复优化的停止后续步骤。
