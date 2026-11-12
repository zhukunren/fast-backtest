# 完整复杂策略闭环

Status: canonical optional walkthrough

本页展示从多能力需求到有效回测、错误修复、绩效修改及停止的完整过程。默认规则仍由
[作者入口](../README.md)和[合同](../CONTRACT.md)拥有；只按当前问题读取本页。
公式和阈值用于接线演示，不规定生产策略的投资方法，也不要求每个任务启用全部能力。

## 1. 固定任务与选择执行形状

信号主线使用[复杂信号参考](../examples/complex_signal_example.py)：实际 amount/float_share 输入、
股票内历史特征、描述性规模中性化、同日排名和宽度、独立指数择时、独立退出意图及账户回撤风控。
其中 amount 使用千元单位；股本先滞后一交易日再乘价格计算规模。这个滞后不能替代真实披露时点核验。
同日横截面输出由框架生成，signal 阶段只消费已有特征。固定槽位是 1×3。

目标仓位任务使用[复杂目标权重参考](../examples/complex_target_weight_example.py)：因果特征、
截面排名、实际持仓偏好、市场状态控制的总敞口及逆波动率绝对权重。固定上限为三只、总敞口 0.6，
单股上限 0.25，截断余量留现金。它没有 signal hook、TopN 槽位或未接通的独立择时/净值风控。
内置分配与自定义目标分别见 portfolio_construction 和 target_weight_decision 能力模板。

开始时记录用户指定的数据身份、股票池、日期、引擎、买卖时点、T+1、费用、组合参数与目标定义。
已有任务沿用原条件；参考模板中的数值必须绑定到任务条件。所有公式保留在当前策略模块内。

## 2. 核验原始输入与能力组合

下面是可复现的合成工程场景。先生成 12 股票、320 交易日、包含指数和额外字段的输入。
工程数据只用于检查作者接口、因果性、工具调用和执行链，不形成投资表现结论。

```powershell
python tools/authoring_capability_eval.py prepare --output output/authoring_walkthrough
$fixtureRoot = (Resolve-Path 'output/authoring_walkthrough/inputs').Path
$fixture = Get-Content -LiteralPath "$fixtureRoot/fixture.json" -Raw | ConvertFrom-Json
$env:LOCAL_DATA_DIR = $fixtureRoot
$env:OFFSET_DAYS = '0'
$env:STATE_MACHINE_JIT = '0'
$env:NET_VALUE_JIT = '0'
$env:KERNEL_THREADS = '1'
$fixed = @(
  '--start-time', $fixture.start_date, '--end-time', $fixture.end_date,
  '--panel-path', "$fixtureRoot/panel.parquet",
  '--override', 'run.run_mode=curve', '--override', 'portfolio.engine=legacy',
  '--override', 'run.signal_available_at=after_close',
  '--override', 'run.exec_buy_timing=next_open', '--override', 'run.exec_sell_timing=next_open',
  '--override', 'run.exec_shift_t1=true', '--override', 'transaction_cost.enable=true',
  '--override', 'trade_constraints.enable_volume_limit=false'
)
python tools/codex_strategy.py contract @fixed --portfolio-num-j 1 --portfolio-num-i 3 --input-field amount --input-field float_share --json
python tools/codex_strategy.py contract @fixed --compose panel_features,extra_price_columns,typed_parameters,cross_section,panel_signals,index_timing,drawdown_risk --input-field amount --input-field float_share --json
python tools/codex_strategy.py contract @fixed --capability cross_section --json
```

查询与回测共用 `$fixed`。contract 的 `--portfolio-engine/--run-mode` 是配置便捷选项；
上面的公共 `--override` 形式可以直接用于两个命令。额外依赖必须进入元数据的 required_fields 和 price_columns。
检查 data_inventory 中真实物理字段、单位、有效日期、缺失和非有限值；未检查的独立指数输入仍可能显示
not_inspected，需按实际提供的指数文件及覆盖核实。能力状态 available 不保证数据已经提供。

每个能力的 `example` 包含完整参考源码、用途、输入要求、执行形状与可观察结果；
full_example_matches_task_mode 只描述执行形状，示例参数仍须遵守任务。
schema_only 表示合同示例，不能作为标准 session 已接通的证据。

## 3. 实现并进行第一轮真实回测

已有候选就继续编辑该文件。新工程场景可以先复制完整信号参考；只在文件不存在时创建。

```powershell
$candidate = 'strategy_library/generated/workflow_example.py'
if (Test-Path -LiteralPath $candidate) { throw '已有策略，请继续编辑原文件。' }
Copy-Item -LiteralPath 'strategies/templates/examples/complex_signal_example.py' -Destination $candidate
python tools/codex_strategy.py backtest --module strategy_library.generated.workflow_example @fixed --min-return 0.01
```

这里固定的 +1% 累计收益只用于演示“有效但未达标”的分支。实际任务使用用户要求的目标，
例如 +400% 的累计收益写为 `--min-return 4.0`，55% 胜率写为 `--min-win-rate 0.55`。
保留当前调用返回的明确输出目录，不从其他运行目录挑选结果。

## 4. 根据真实反馈决定修改

读取本轮 summary.json，顺序为 run_valid、invalid_reasons、targets_met、metrics、diagnostics_summary、data_inventory。

- 如果 loader 报 universe_assumption 类型错误，检查元数据对象，修正同一文件，再用原命令回测。
- 如果缺少 amount 或 float_share，检查输入事实及两处依赖声明。必要字段实际不存在时报告缺口。
- 如果发生行序、OHLCV、条件索引或未来引用错误，本轮无效；修复具体计算，不能用该轮收益选择参数。
- 如果运行有效但没有交易，先区分预热、候选资格、截面有效样本、指数过滤及执行约束。
  例如候选进入择时前已有数量、择时后为零，只支持“此阶段拒绝候选”的观察，不能直接推断应关闭择时。
- 如果有交易但未达标，结合持有时长、退出、成本和集中度提出修改假设。在现有策略说明里记录
  事实、原因假设、修改位置、预期变化和代价，然后修改对应公式或阈值，保持固定命令。

对中性化而言，样本不足或秩亏可能产生 NaN；保留缺失，并在后续资格中显式处理。
对量纲而言，成交额与股本不能直接混用。对信号而言，指数过滤和回撤风险缩放不能替代退出意图。
需要定位单股时，在完整股票池计算后用 `--panel-debug-stock` 查看投影；不改股票池来解释原回测。

此过程可以有多轮，但每一轮只使用本轮真实输出。工具退出码 0、代码编译成功和自己填写的摘要均不能代替有效性。

## 5. 停止并保留对应版本

首次 `run_valid=true` 且 `targets_met=true` 时，普通迭代返回 `suggested_next_action=stop_and_preserve`。
保留对应源码、固定命令、summary.json 和输出目录；此后改源码需要重新回测才有对应证据。
未请求目标时 targets_met 为 null。未达标、缺数据或用完用户明确预算时保留真实状态，不能标为完成。
promotion/sealed validation 仍只在用户明确请求时进入。

## 6. 动态目标权重的对应过程

选择 target_weight 后，对查询与回测同时使用 `--target-weight-curve` 或 `--target-weight-assess`，
移除与该执行合同冲突的普通引擎覆盖。绑定任务的 target_exposure、max_positions、rebalance_frequency，
对应账户限制也用同一 `--override` 设置。读取实际账户快照和已有特征，返回账户总权益的绝对权重。
空字典是清仓意图，None 是不产生新目标；actual_weights 表示实际账户，last_target_weights 表示上次目标。
curve 的交易活动依据 fills；为零的评估交易段数不能解释成没有成交。

## 显式自主调用验收

以下入口会调用真实模型，默认作者门禁不运行它。每次使用新的输出目录，失败产物保留。

```powershell
python tools/authoring_capability_eval.py autonomous --output output/authoring_autonomous/complex_signal_01 --scenario complex_signal --timeout 600
python tools/authoring_capability_eval.py autonomous --output output/authoring_autonomous/repair_invalid_01 --scenario repair_invalid --timeout 600
python tools/authoring_capability_eval.py autonomous --output output/authoring_autonomous/repair_unmet_01 --scenario repair_unmet --timeout 600
python tools/authoring_capability_eval.py autonomous --output output/authoring_autonomous/missing_inputs_01 --scenario missing_inputs --timeout 300
```

模型在实际源码副本中自主读文档、编辑唯一候选、执行 canonical CLI、读取产物和迭代。
控制器保存固定输入、源码指纹、原始工具事件、命令错误、首轮通过情况及回测次数；检查固定条件与达标停止。
最后由工作区外的当前框架使用冻结输入重放候选，模型的最终文字不能自行决定通过。
执行策略拒绝命令时记录 environment_blocked 并保留原始事件与 stderr；没有真实回测的轮次不计为自主验收通过。
这是作者工程验收，不是 OS 沙箱安全验收、所有能力组合覆盖或投资有效性证明。
