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

- `iterative_template.py`：新方案 A/B 输入。中性、无 Alpha 公式，整个模块可由 Codex 自由重构。
- `template_legacy_1268.py`：旧方案 A/B 输入，从
  `d840205:strategies/templates/template.py` 原样恢复，共 1,268 个物理行，不在实验期间修改或删除。
- `template.py`：当前 rule-first 可运行参考和回归夹具，不是新策略默认公式。
- `factor_template.py`：factor 参考和回归夹具，不是新策略默认公式。
- `template_original_full.py`：历史模块名兼容入口，当前复用 `template.py`。
- `runtime.py` / `guardrails.py` / `timing_runtime.py`：固定框架适配与信号边界。
- `AI_STRATEGY_CONTRACT.md`：按需深入参考，不是每轮必读上下文。
- `examples/`：显式选择的写法示例，不作为默认生成上下文。
- `../authoring/`：现有 scaffold、capability 和 recipe 兼容入口；只在需要时使用。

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
- `sort_spec` 引用列只决定同日候选的 TopN 优先级，不表示仓位权重。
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

## 新旧 A/B

- A 组：`template_legacy_1268.py`。
- B 组：`iterative_template.py`。
- 两组使用同一模型、用户目标、基础 commit、数据、日期、engine、费用、组合参数、工具权限和停止
  条件。
- 每组只维护一个策略文件，达标或达到相同迭代/时间预算后停止。
- 核心结果只记录是否达标、达标迭代数、总耗时、有效/无效回测数、最佳目标差距和最终指标。

旧模板与新模板都是稳定实验资产。实验结束后也不自动删除，除非用户明确批准。
当前只完成模板合同和工程回归，人工长迭代 A/B 尚未执行；不得把 compile、import、静态检查或
性能 smoke 通过解释为任一模板已经赢得 A/B。

## 正式验证

campaign、promotion 和 sealed validation 是用户明确要求时才进入的独立流程。它们不属于默认策略
生产模板，也不是目标窗口反复优化的停止后续步骤。
