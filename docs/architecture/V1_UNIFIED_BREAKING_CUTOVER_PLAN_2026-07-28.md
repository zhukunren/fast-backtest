# V1/Web 7-Product Panel Cutover Implementation Plan

Status: DONE (closed)
Document ID: V1-UBCP-2026-07-28
Opened: 2026-07-28
Revised: 2026-08-04
Closed: 2026-08-04
Scope: current publication manifest 7 products; Web curve/batch only
Timebox: at most 2 working days or 16 implementation hours after the first product-code edit

本文替代此前把 22 个 Web 目录、single、全仓合同、质量认证和生产发布绑定在一起的治理方案。本版只处理
当前 publication manifest 已正式管理的 7 个产品及 Web curve 所经过的 batch signal 路径。

Git 保存实施过程。本文不维护 owner、状态流水、commit SHA、证据 hash、checkpoint 或候选版本。当前代码
事实仍以 `CURRENT_ARCHITECTURE.md` 为准。

本计划已按 `DONE` 终态关闭。S1 至 S4 不再继续执行或扩展；第 8 节候选项只有在用户给出新的独立目标和
时间盒后才能启动。

## 1. 固定产品面与已知起点

`web/strategy_publication_manifest.json` 当前只有以下 7 个正式条目。本轮不得把其他 Web 目录加入 manifest。

| 产品 | 当前 panel hook | 本轮动作 |
| --- | --- | --- |
| `codex_2024_2026_qualified_reclaim_chase` | 已有两个 hook | 复用并接入产品路径 |
| `codex_2024_now_ret400_win55_2x2` | 已有两个 hook | 复用并接入产品路径 |
| `codex_post_burst_quiet_reclaim` | 已有两个 hook | 复用并接入产品路径 |
| `codex_chase_dd_control_breakout` | 缺少 | 迁移 |
| `codex_chase_momentum_breakout` | 缺少 | 迁移 |
| `codex_focus_medium_frontier_ge2` | 缺少 | 迁移 |
| `codex_fresh_accel_chase_breakout` | 缺少 | 迁移 |

仓库中另外 15 个 `web/strategy_library/` 目录不是本轮产品范围。它们可以继续保留现状，但不得因为本轮执行
自动进入 manifest、迁移清单或验证矩阵。

现有 batch 已具备 panel signal 快路径：生成全市场 signal panel 后可以直接构造
`BatchBacktestResult`，跳过逐股 `trade_function()`。本轮复用这条路径，不新建第二套 decision pipeline。

现有 single 仍使用 `backtest_one_stock()`、`trade_func`、`SinglePayload` 和单股 artifact 合同。把它改成
portfolio `SignalDecision` 会牵动 engine mode、risk、execution 和 artifact，因此 single 明确排除，不作为
本轮完成条件。assess 同样不进入本轮。

## 2. 结果与终态

本轮目标路径固定为：

```text
current manifest product + Web curve request
-> load one normalized panel
-> build_panel_features(panel)
-> build_panel_signals(panel)
-> existing filters and deterministic TopN
-> existing SignalDecision and execution/accounting
-> existing Web publication/cache payload
```

`DONE` 只要求以下结果：

1. 当前 7 个 manifest 产品都具有可调用的 `build_panel_features(panel)` 和
   `build_panel_signals(panel)`；
2. Web curve 对这 7 个产品以 `trade_func=None` 进入强制 panel signal 路径，不进入逐股策略 callback；
3. panel source、hook 或合同缺失时明确失败，不回退 product `trade_function()`；
4. execution、cash、position、net value、HTTP、Pydantic、TypeScript 和 cache payload shape 保持不变；
5. 产品运行失败会发布或展示本次失败状态，不继续把同配置的旧成功 cache 当作当前成功；
6. 第 7 节固定验证在预算内通过，或只剩已确认与本次 diff 无关的既有/环境失败。

本计划只有三个终态，三者都会关闭当前计划：

- `DONE`：S1 至 S4 的固定代码结果完成；
- `PARTIAL_COMPLETE`：时间盒或重试预算耗尽。若 S3 尚未通过，产品默认入口保持旧行为，已完成的非激活
  panel hook/公共代码可以保留，但不得宣称切换完成；
- `STOPPED_SCOPE_BLOCKER`：完成 S1 至 S4 必须修改第 3.2 节排除的系统。停止实施，不扩大计划，也不把
  blocker 改写成新阶段。

终态公式固定为：

```text
CLOSED = DONE | PARTIAL_COMPLETE | STOPPED_SCOPE_BLOCKER
```

计划关闭不等于生产发布、资金认证或全仓债务清零。

## 3. 冻结范围

### 3.1 纳入

- signal 策略以 `trade_func=None + 两个 panel hooks` 选择强制 panel 路径所需的最小 orchestration/batch 改动；
- 当前 7 个 manifest 产品，实际只迁移第 1 节列出的 4 个缺 hook 策略；
- 7 个产品的 canonical source、Web snapshot/config 和现有 manifest hash/mapping；
- Web curve、publication、catalog、runtime 和 cache generation 的直接产品消费者；
- 产品失败 cache 不覆盖/伪装为旧成功结果的必要修复；
- 直接覆盖上述行为的聚焦测试和完成后的当前事实文档。

### 3.2 排除

- single、assess 和 `fixed_rebalance`；
- 不在当前 manifest 中的另外 15 个 Web 目录及所有非产品研究/generated/custom 策略；
- 全局 `ResolvedConfig`、环境变量、run mode、engine binding 或所有状态 owner 的统一；
- diagnostics one-shot、cash execution、trade segments、net value 和通用 batch coordinator 重构；
- `StrategyDetailPage.vue`、前端 DOM/CSS、API data layer 和 TypeScript 类型改版；
- 作者 template、scaffold、capability registry、strategy-research skill 和上传 validator 的迁移；
- 全仓 `trade_function`、timing hook、reset hook 或 `panel.use_signal_hook` 文本归零；
- 新 release controller、snapshot、journal、CAS pointer、rollback state machine 和生产部署；
- 新 audit、gate、probe、evidence、validator、baseline、benchmark 或状态工具；
- 384/500/5511、formal perf、配对 RSS/USS、coverage、全仓 Mypy/Ruff、tag/clone 和 full gate；
- `core/` owner 搬迁、`projects/engine_v2/`、`projects/engine_v3/`、`src/jshs/`。

## 4. 防扩边与预算规则

1. 只执行 S1 至 S4，不增加第五个阶段，不恢复旧工作包编号。
2. 总时间盒从首次修改产品代码开始计算，最多 2 个工作日或 16 个实现小时，以先到者为准。
3. 每个阶段只允许一次实现和一次聚焦修复；仍失败则进入 `PARTIAL_COMPLETE` 或
   `STOPPED_SCOPE_BLOCKER`。
4. 四个待迁移策略各只允许一次迁移和一次纠正。一个策略仍失败时可以完成其余策略，但不得激活 S3；
   预算结束后关闭为 `PARTIAL_COMPLETE`。
5. 每条固定验证命令最多初跑一次、修复后重跑一次。不得为了继续重试新增工具、fixture 系统或证据层。
6. 只有本次 diff 引入的失败或直接阻止当前阶段代码被调用的缺陷可以在本轮修复。
7. 其他发现最多写入最终交付说明一行，不修改本计划、不增加测试矩阵、不自动进入候选改进项。
8. S3 通过前，Web 产品默认入口不得切到新路径；避免留下部分产品新、部分产品旧的活动状态。
9. 不因偶然维护性、coverage 或性能数字变化同步修改债务工具、预算常量或登记表。
10. 本轮新增治理/审计/evidence 工具数固定为 `0`，新增运行时兼容 wrapper 数固定为 `0`。

## 5. 最小代码合同

### 5.1 路由合同

signal 路径按以下现有输入组合选择行为：

```text
trade_func is None + strategy has both panel hooks
-> mandatory panel signal path

callable trade_func
-> existing non-product behavior remains unchanged

trade_func is None + missing panel hook/panel source
-> ConfigurationError; no per-stock fallback
```

`backtest` 不读取或 import Web manifest。Web composition 只对当前 manifest 产品传入 `trade_func=None`；
通用 backtest 根据现有 strategy/descriptor/hook 判断路径。这样不增加新的全局 mode、feature flag 或产品
registry 副本。

panel 路径产生 `signal_frames` 和 `price_frames` 后继续使用现有 signal processor、filters、TopN、
`SignalDecision` 和 execution。`run_signal_pipeline()` 已可从 `ctx.strategy` 和显式 signal frames 工作；只放宽
仍把 `trade_func` 当作必填的 orchestration 签名和前置检查。

产品 panel 快路径必须在 worker 计划前返回，因此不得进入会重新加载策略并解析 `trade_function()` 的通用
逐股 worker。非产品 worker 代码不在本轮重构。

### 5.2 策略合同

本轮产品只要求两个 hook：

```python
def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    ...

def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    ...
```

只保留会直接影响结果的约束：

- 输入键 `stock_code, trade_date` 唯一，并以稳定顺序处理；
- 所有 `shift()`、`pct_change()` 和 rolling 按 `stock_code` 分组；
- feature 输出保持键、行数、原始行序和 OHLCV；
- signal 输出包含现有 guardrail 所需 raw signal 和 `sort_spec` 引用列；
- 策略不逐股读取数据库，不写输出文件，不依赖跨 run module-global 状态；
- 原阈值、score、买卖条件、metadata 和现有 timing/tradability 语义不主动修改。

本轮不建立完整 `timing_specs`、reference identity 或新 strategy schema。需要 index/board timing 的产品复用
现有注入和 filter；若完成迁移必须新增声明式数据系统，则进入 `STOPPED_SCOPE_BLOCKER`。

### 5.3 Web/cache 合同

- manifest 条目数保持 7，不把目录存在等同于正式产品；
- canonical root source 是修改入口，Web snapshot 使用现有 publication 机制同步；
- catalog/detail/curve/holdings/trades payload 不变；
- cache schema、generation layout 和 current pointer 不变；
- 本次运行失败时，catalog 必须显示 failed/config_failed，不能因 cache config 相同继续显示旧 completed；
- 不新增 release snapshot 或生产 pointer。

## 6. 四个代码阶段

### S1：打通强制 panel 产品入口

代码动作：

- 在 orchestration route 和 `SignalDecisionPipeline` 中，只对具有两个 panel hooks 的 signal strategy 接受
  `trade_func=None`；
- 在 batch panel 选择中，把 `trade_func=None` 解释为强制 panel signal，不再要求
  `panel.use_signal_hook=true`；
- panel source、descriptor 或任一 hook 缺失时直接失败；
- 保持 callable `trade_func` 的非产品路径现状；
- 复用 `build_panel_signal_batch_result()`、现有 signal processor 和 TopN，不新建 result/schema；
- 用一个已有 panel 产品打通小 universe curve，证明没有进入逐股 worker。

退出条件：已有 panel 产品能够以 `trade_func=None` 完成 curve decision build，且缺 panel 前置时明确失败。

### S2：迁移四个缺 hook 产品

迁移对象固定为：

- `strategy_library/generated/codex_chase_dd_control_breakout.py`；
- `strategy_library/generated/codex_chase_momentum_breakout.py`；
- `strategy_library/builtin/codex_focus_medium_frontier_ge2.py`；
- `strategy_library/generated/codex_fresh_accel_chase_breakout.py`。

代码动作：

- 把逐股时序指标改为按 `stock_code` 分组的 panel transform；
- 保留原有业务条件和 metadata，不借迁移调整策略表现；
- 移除这四个产品 panel hook 对 module-global/lru cache 的依赖；非产品 reset/caches 不处理；
- 核对另外三个已有 hook 产品满足同一键、行序和 OHLCV 合同；除直接缺陷外不重写它们；
- 最多新增一个参数化产品合同测试文件，覆盖 manifest 7 项的加载、hook 和基本不变量。

退出条件：当前 manifest 的 7 个产品全部满足最小 panel 合同。

### S3：切换 Web curve 与 cache

代码动作：

- Web product composition 对当前 7 项传入 strategy/descriptor，但不解析或传递产品 `trade_func`；
- 7 项配置使用可用的完整 panel source，删除其产品配置中的 hook 双路径选择；
- manifest 仍为原 7 项，只更新必要的 canonical source/snapshot/config hash；
- catalog/runtime/cache generation 使用新 curve 路径；
- 修改失败 cache 行为，使当前失败状态取代或遮蔽同配置旧成功状态；
- 删除只服务于这 7 项逐股 fallback 的 Web 参数、分支和 fixture。

S3 的产品默认切换只在本阶段聚焦测试通过后生效。若一次修复后仍失败，不激活默认入口并关闭为
`PARTIAL_COMPLETE`；不得增加兼容层维持混合状态。

退出条件：7 个产品的 Web curve 均无法进入逐股策略 callback，现有 cache/catalog 消费者仍使用原 payload。

### S4：收口和一次最终验证

- 删除已经没有当前产品消费者的 product-only wiring；
- 不删除非产品 `TradeFunction`、`StrategyLike`、worker、template、single 或研究路径；
- 按第 7 节运行尚未运行过的最终命令，不重跑已通过的阶段矩阵；
- `DONE` 时更新 `CURRENT_ARCHITECTURE.md` 的事实描述；
- 计划状态改为 `DONE`，本文件仅保留为范围记录；移除专属文档合同测试，不重新运行代码验证，也不重新
  打开改造。

## 7. 固定写集与验证预算

### 7.1 固定写集

允许修改：

- `backtest/engine_batch.py`、`backtest/orchestration/runner.py`、
  `backtest/orchestration/signal_pipeline.py` 及其直接聚焦测试；
- 第 6 节列出的四个 canonical strategy source，以及三个已有 hook source 的直接缺陷；
- 当前 7 项的 `web/strategy_library/<name>/config.ini`/snapshot；
- `web/strategy_publication_manifest.json`、现有 publication/catalog/runtime/cache generation 的直接消费者；
- 一个参数化产品 panel 合同测试文件；
- 完成后的当前事实和索引文档。

禁止新增 runtime 模块、兼容 wrapper、工具脚本、状态文件或第二个测试框架。现有 snapshot publication 工具
可以执行，但不得在本轮修改或复制。

### 7.2 阶段验证

S1 只运行：

```powershell
python -m pytest tests/test_engine_batch_panel.py tests/test_signal_guardrails.py -q
```

S2 只运行新增/更新的产品参数化合同测试，以及直接受影响的现有策略测试；不为 7 项分别建立端到端矩阵。

S3 只运行：

```powershell
python -m pytest tests/test_engine_batch_characterization.py tests/test_strategy_snapshot_publication.py web/tests/test_strategy_library_catalog.py web/tests/test_cache_generation.py -q
```

已通过的阶段命令不在 S4 重跑。

### 7.3 S4 最终一次命令

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
git diff --check
```

固定 TopN 数据在本机已经可用时追加一次：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

每条命令最多初跑一次、修复后重跑一次。本轮不运行 full quality gate、coverage、全仓 Mypy/Ruff、Web
frontend build、formal perf、配对容量、report validator、tag/clone 或 release drill。

## 8. 关闭后可独立选择的改进

以下内容来自原治理计划中有实际代码价值的部分，但不是本计划阶段、依赖或默认后续：

1. 让作者 template/scaffold 的产品 profile 默认生成 panel hooks，并拆开 signal/target-weight 协议；
2. 把 multi-start 从递归完整 session 改成 prepared one-shot execution；
3. 删除 trade-segment 中未使用的 `trade_func`，再按需要引入窄 request/result；
4. 把现金执行的宽参数和 dict 结果改成 typed request/policy/result；
5. 只对 panel source/path/table/workers 做一次性 resolved config；
6. 有实际前端需求时再拆分详情页；有真实生产部署需求时再设计原子 release/rollback。

每项只有在用户重新选择并给出独立目标和时间盒后才能启动。一个候选项失败不得重开本计划，也不得自动
启动下一个候选项。
