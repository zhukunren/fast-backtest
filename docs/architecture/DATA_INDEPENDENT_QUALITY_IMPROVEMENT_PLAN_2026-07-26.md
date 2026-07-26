# Data-Independent Quality Improvement Plan

Status: approved / active
Approved: 2026-07-26
Last verified: 2026-07-27

本计划用于在暂时没有新增可信外部数据源的条件下，继续提高主项目的工程质量、离线正确性、
可维护性和发布可追溯性。计划只承诺能够由当前代码、现有 fixture、合成数据和固定本地输入证明的
结论；真实数据偏差、正式全引擎 A/B、券商成交校准和资金生产认证继续保持
`deferred_external_data`，不得用离线结果替代。

活动计划完成后从工作树删除，由 Git 历史保存，不复制到 `docs/archive/`。长期事实回写
`CURRENT_ARCHITECTURE.md`，剩余债务和精确棘轮回写 `MAINTAINABILITY_DEBT_REGISTER.md`。

## 1. 当前基线

2026-07-26 dirty worktree 的完整门禁诊断结果如下。该结果可以作为本计划的工程基线，但不是绑定
clean commit 的正式 release evidence。

| 维度 | 当前实测 |
| --- | ---: |
| 后端测试 | 2,089 passed |
| 后端 overall statement / branch / combined | 80.01% / 66.00% / 76.38% |
| 前端单测 | 128 passed |
| 前端全源 statement / branch / function / line | 62.75% / 53.13% / 58.55% / 65.03% |
| 500 行 Python 存量 | 61 个 / 47,204 行 |
| 圈复杂度 15 存量 | 36 个 / excess 161 / max 29 |
| 超过 1,200 行 Python 文件 | 0 |
| 圈复杂度超过 30 的函数 | 0 |
| 性能 smoke | compare 0.037s / RSS 91.5 MiB，均在预算内 |
| 依赖审计 | Python 与前端均为 0 个已知漏洞 |

六组后端 combined coverage 当前为：

| 分组 | 当前 combined | 当前 floor | 已登记 next target |
| --- | ---: | ---: | ---: |
| config/contracts | 73.50% | 73.46% | 75.00% |
| data/cache | 77.86% | 77.86% | 80.00% |
| execution/netvalue/trading | 81.15% | 80.98% | 82.00% |
| orchestration/allocation | 81.11% | 80.75% | 82.00% |
| strategies runtime/static | 47.86% | 47.86% | 52.00% |
| Web backend | 76.28% | 76.28% | 77.00% |

Artifact Schema 和 Engine Registry 已完成实施：生产 writer 显式发出 `ArtifactSource`，制品目录和
五个内置引擎注册表均不可变；外部 engine 注册、目录扫描和入口点发现不属于产品边界。本计划不
重新设计这些已完成合同，只补充一致性证据并防止回潮。

## 2. 目标与非目标

### 2.1 目标

1. 形成绑定单一 clean commit、身份稳定、可验证的 full-gate 正式证据。
2. 补齐当前实际使用的前端核心页面和图表组件测试，提高全源覆盖率及门禁。
3. 使用确定性合成数据验证交易约束、策略运行时和引擎不变量，不依赖新增行情源。
4. 将六组后端 coverage 推进到已登记的 next targets，并为日常修改留出余量。
5. 实质降低大文件和复杂度存量，不用薄 wrapper、测试拆分或复制代码制造指标改善。
6. 强化制品 generation 和五引擎能力矩阵的离线一致性、损坏拒绝及回滚证据。
7. 预先固定未来外部验证所需的输入身份、报告 schema、差异口径和 deferred 状态协议。

### 2.2 非目标

- 不接入未经单独批准的新数据供应商、券商接口或远程服务。
- 不增加外部 engine/plugin 注册、动态发现、包扫描或 entry point。
- 不改变 `GENERATION_PROTOCOL_VERSION=1`、`RELEASE_ID=v1-schema-v2` 或 manifest shape。
- 不为了覆盖率改变交易语义、放宽 fail-closed 校验或加入生产特例。
- 不把离线 fixture、合成数据、TopN 切片或 full gate 宣称为资金生产认证。
- 不处理独立项目目录，也不把其能力重新并入主项目。

## 3. 执行原则

- **行为优先**：测试公共行为、不变量和失败恢复；不为执行某一行而冻结实现细节。
- **确定性优先**：所有文件枚举使用 `casefold()` 排序；任何 `shift()`/rolling 前按
  `trade_date` 排序；随机场景必须固定 seed 并输出最小失败样本。
- **合同优先**：owner、schema、engine capability、路径、哈希、状态迁移和发布身份全部
  fail closed；错误信息必须可定位。
- **棘轮只降不升**：测试改善后同步收紧门槛；普通修复不得把预算抬到新的实测值。
- **策略实现不设体积上限**：`strategy_library/{builtin,custom,generated,validated}/**` 和
  `web/strategy_library/**/strategy.py` 的具体策略实现不受 Python 行数、圈复杂度、函数/指标复杂度
  或公共 helper 提取要求限制，允许 AI 在单个策略内完整表达逻辑。
- **策略合同不豁免**：上述范围仍必须通过源码安全、静态检查、未来数据/因果性、schema、信号、
  运行时合同与 coverage 门禁；`strategies/` 框架、模板和 `strategy_library/_timing_helpers.py` 继续
  纳入维护性棘轮。
- **性能不可交换**：覆盖率和抽象改善不能换取耗时或进程树 RSS 回退。
- **边界诚实**：没有可信外部数据时只完成协议和 dry-run，不制造通过结论。
- **小批次提交**：每个工作包保持可独立回滚，并有聚焦验证；跨包共享抽象必须有明确 owner。

## 4. 工作包

### QI-00 活动文档与基线一致性

范围：

- 将本计划加入 `docs/README.md` 与 `docs/architecture/README.md`。
- 修正债务登记中 Artifact Schema / Engine Registry “尚未实施”的过时状态。
- 核对 `.gitattributes`、Git 配置和实际文件编码；只有存在统一仓库策略时才机械规范 EOL，禁止
  为消除提示制造全仓无语义 diff。
- 保留本节基线的 dirty-worktree 性质，不把诊断报告提升为正式证据。

验收：

- 文档索引只有一个活动计划入口，不恢复已删除计划。
- `tests/test_documentation_contracts.py` 覆盖新入口和活动文档边界。
- `git diff --check` 无空白错误；EOL 决策有明确结论。

### QI-10 前端核心组件和工作流测试

第一步先对全源零覆盖文件做可达性分类：实际路由/组件引用仍可达的文件进入测试；已不可达的旧
实现按产品边界删除或显式退役，不为死代码补测试。

首批检查对象：

- `features/detail/StrategyDetailModern.vue`
- `features/detail/StrategyDetailPage.vue`
- `components/CorrelationMatrixPanel.vue`
- `components/HoldingsHeatmapPanel.vue`
- `components/DrawdownChartPanel.vue`
- `components/ReturnHeatmapChart.vue`
- `components/CompareChartsPanel.vue`
- 详情页的折叠、导航、空状态、加载状态和错误状态组件

测试矩阵：

| 类别 | 必须覆盖的行为 |
| --- | --- |
| API 状态 | 成功、空结果、超时/失败、重试、缺字段、`null` |
| 图表输入 | 单点、常量序列、负收益、缺口、异常值、长标签 |
| 页面交互 | 路由切换、策略切换、筛选、折叠、导航、恢复默认值 |
| 数据边界 | 零交易、单日净值、空持仓、无回撤、无基准 |
| 响应式 | 关键详情/对比工作流的桌面和移动视口无重叠、无裁切 |

验收：

- 前端全源 coverage 达到 statement `>=70%`、branch `>=60%`、function `>=65%`、line
  `>=70%`。
- 活动核心组件不得保持 0% statement coverage；删除的不可达组件必须有引用清单证据。
- 先取得 fresh 原始计数，再在同一变更中收紧 `vitest.all.config.ts`，不得预调阈值或降低现值。
- `npm run test:unit`、`npm run test:coverage:all`、类型检查、生产 build 和 bundle 审计通过。
- 关键详情/对比工作流用浏览器在桌面和移动视口做截图检查，控制台无新增错误。

### QI-20 合成交易语义与策略运行时验证

建立小型、确定性的 DataFrame/配置 fixture 矩阵。fixture 只包含证明规则所需的最少交易日和证券，
预期结果由合同直接推导，禁止复制生产实现计算 expected。

| 场景族 | 必须覆盖的场景 |
| --- | --- |
| 可交易性 | 涨停不可买、跌停不可卖、停牌、零量、缺 next bar |
| 时序 | T+1、同日多信号、窗口末端、非交易日调仓、乱序输入 |
| 成本 | 最低佣金、印花税、滑点、零费用、极小成交额 |
| 资金仓位 | 空仓、满仓、现金缓冲、总敞口、单票上限、资金不足 |
| 组合选择 | 排名并列、重复证券、分组上限、候选不足、稳定排序 |
| 强平 | `mark_to_market`、`tradable_only`、`force` |
| 固定调仓 | 月/季/年/自定义日期、缺价格、目标权重边界 |
| 元变测试 | 输入行顺序变化、重复运行、等价配置别名、无未来泄漏 |

重点对象按 fresh coverage、合同风险与框架复杂度联合排序，至少包括策略模板、
`backtest/signal/inputs.py`、交易状态机和固定调仓入口。validated 等具体策略实现只验证行为、
因果性和运行时合同，不以代码行数或圈复杂度决定是否拆分。

验收：

- 每个场景有最小输入、明确不变量和可复现失败输出。
- 乱序输入与排序输入得到相同语义结果；`shift()`/rolling 路径有排序合同测试。
- 同一输入重复运行的关键结果、制品语义 manifest 和错误分类稳定。
- 不使用在线 DB、远程网络、当前日期或未固定随机性。

### QI-30 后端覆盖率余量与门禁收紧

QI-20 提供交易/策略主增量；本包补充配置、缓存、Web 后端和编排失败路径。优先覆盖：

- cache 缺失、过期、损坏、schema 不匹配、空切片和回退拒绝；
- Web 权限失败、非法路径、generation 损坏、回滚和并发 gate；
- 配置非法组合、错误聚合顺序、默认值/别名边界；
- session 中断、部分制品、旧 current 保持和异常清理。

关闭目标沿用 `config/coverage-groups-v1.json` 已登记 next targets：

| 分组 | statement | branch | combined |
| --- | ---: | ---: | ---: |
| overall | >=80% | >=70% | >=80% |
| config/contracts | >=80% | >=70% | >=75% |
| data/cache | >=82% | >=70% | >=80% |
| execution/netvalue/trading | >=86% | >=70% | >=82% |
| orchestration/allocation | >=86% | >=70% | >=82% |
| strategies runtime/static | >=50% | >=60% | >=52% |
| Web backend | >=81% | >=67% | >=77% |

验收：

- 339 个 tracked 或未忽略产品文件继续完整归组或具名排除；不得扩大模糊 exclusion。
- 达到目标后按 fresh 原始 covered/total 计数同步收紧 manifest 与独立精确合同。
- 禁止 `pragma: no cover`、批量 ignore、空断言、重复测试或只导入模块来制造数字。
- 全局、分组和逐文件报告均可由同一 full-gate coverage JSON 重算。

2026-07-27 fresh 单次运行结果为 `2266 passed`，清单为
`339 tracked / 306 grouped / 33 exclusions`。overall 原始计数为 statement
`26739/31711`、branch `7728/10996`、combined `34467/42707`；overall 与六组 floor 已按原始
比例向下截断同步收紧，未降低任何旧门槛。

### QI-40 大文件与复杂度清债

先生成 fresh maintainability/complexity JSON，将候选按“复杂度、低覆盖、变更频率、职责数量”排序。
优先处理同时满足至少两个条件的模块，不预设为了拆分而拆分。

实施约束：

- 提取有独立领域职责的纯函数、解析器、状态对象或 I/O adapter。
- facade 只保留稳定公共入口和编排，不复制实现、不增加循环依赖。
- 不通过拆测试文件、增加薄 wrapper、移动整段代码到同等大文件来抵债。
- 热路径拆分前后必须保持调用次数、数据复制量、缓存 owner 和延迟导入边界。
- 维护性审计使用 `tools/maintainability_scope.py` 的共享范围策略；具体策略实现不计入本节行数和
  C901 预算，也不要求把函数或指标提取到公共工具。

本计划最小关闭目标：

| 指标 | 当前 | 关闭目标 |
| --- | ---: | ---: |
| 500 行文件数 | 61 | <=58 |
| 500 行存量总行数 | 47,204 | <=45,700 |
| 复杂度 15 热点数 | 36 | <=32 |
| advisory excess | 161 | <=145 |
| 最大复杂度 | 29 | <=29，且不得新增同级热点 |
| 1,200 行文件 / 复杂度 30 硬热点 | 0 / 0 | 保持 0 / 0 |

2026-07-27 实施后，受门禁范围已降至 `55` 个 / `43,602` 行，复杂度降至
`32` 个 / excess `137` / max `29`，硬热点保持 `0 / 0`，达到本工作包关闭目标。

验收：

- 每次改善同步下调工具常量和债务登记，不能等到最后批量改基线。
- 行为测试、Ruff、Mypy、性能和 RSS 不回退。
- 拆分后的 owner、导入方向和运行时模块预算通过边界测试。

### QI-50 Artifact/Engine 离线一致性强化

Artifact 增量：

- source 枚举顺序变化不影响 manifest artifact 排序和语义摘要；
- duplicate path、cardinality、owner/schema、size/hash、READY/current 身份逐项损坏拒绝；
- staging/publish 中断保持旧 current，失败清理不误删 ready generation；
- READY generation 回切、损坏 current 和不支持协议版本的错误分类稳定；
- run-result-only、session-complete 和 Web cache 三类 golden semantic manifest 保持兼容。

Engine 增量：

- 五个 ID、API version、factory identity、supported modes、decision/execution kind、
  requires-strategy 形成单一参数化能力矩阵；
- registry import 不加载 vectorized/broker/rebalance 可选实现；
- 非法 ID、空/重复注册、能力矛盾和 factory identity mismatch 全部拒绝；
- 对合同上应等价的离线场景执行配对比较；真实市场全引擎 A/B 仍保持 deferred。

验收：

- 生产路径静态扫描继续为 0 次 reverse inference 调用。
- `core` 不重新拥有第二份 engine ID whitelist，也不反向导入 `backtest`。
- 不新增运行时注册 API、目录扫描、任意 import 或 entry point。
- 协议版本、release ID 和 manifest shape 精确不变。

### QI-60 外部验证就绪协议

本包只准备未来输入和报告合同，不需要也不伪造外部数据结果。

交付：

- 行情快照身份：provider、市场、日期范围、复权口径、时区、schema、SHA-256、字节数、行数。
- 全引擎配对报告：候选 commit、配置摘要、逐引擎净值/成交差异、允许差异原因和失败阈值。
- 券商对账报告：订单、成交、费用、拒单、撤单、交易日历和价格口径字段。
- 资源报告：同输入的配对 elapsed、进程树 peak RSS、重复次数和聚合统计量。
- 状态枚举：`completed_offline_engineering_evidence`、`deferred_external_data`、
  `not_production_capital_certification`；缺可信输入时只能进入后两类。

验收：

- schema 和 validator 可用合成最小样本执行成功/失败 dry-run。
- 缺 provider identity、hash、日期范围或候选 commit 时 fail closed。
- 文档和工具不会把 deferred 显示为 pass，也不会影响当前离线 full gate 的诚实结论。

### QI-70 正式收口与发布证据

前置条件：QI-10 至 QI-60 全部完成，代码和文档已经提交，`git status --short` 为空。

正式命令：

```powershell
$fullGateSha = git rev-parse HEAD
$fullGateReport = "output/tools/full_quality_gate/full-$fullGateSha.json"
python tools\audit_full_release.py
python tools\full_quality_gate.py --profile full --include-web-build --include-topn-slice --json-out $fullGateReport
python tools\validate_full_gate_report.py $fullGateReport --expected-profile full --expected-commit $fullGateSha --require-web-build --require-topn-slice
git rev-parse HEAD
git status --short
```

验收：

- 报告 profile 为 full，起止 commit 相同且 clean，`identity_stable=true`。
- required steps、Web build、两套前端 coverage、TopN、性能和 hotpath 全部通过。
- 报告通过 portable schema-v2 validator，不包含被禁止的宿主绝对路径。
- 最终 SHA 仍等于 `$fullGateSha`，工作树仍为空。
- 当前事实、债务棘轮和验证文档完成回写；本活动计划从工作树删除并从索引移除。
- 外部数据缺口继续明确归类，不因工程收口改写为资金生产认证。

## 5. 依赖顺序

| 顺序 | 工作包 | 依赖 | 可并行关系 |
| ---: | --- | --- | --- |
| 1 | QI-00 | 无 | 计划激活时完成 |
| 2 | QI-10 | QI-00 | 可与 QI-20、QI-50 并行实施 |
| 2 | QI-20 | QI-00 | 可与 QI-10、QI-50 并行实施 |
| 2 | QI-50 | QI-00 | 可与 QI-10、QI-20 并行实施 |
| 3 | QI-30 | QI-10、QI-20、QI-50 的覆盖增量 | 与 QI-40 部分并行 |
| 3 | QI-40 | QI-20 提供关键行为保护 | 与 QI-30、QI-60 部分并行 |
| 3 | QI-60 | QI-00 | 不依赖真实数据 |
| 4 | QI-70 | 其余全部工作包 | 只能最后执行 |

同一文件的重构和测试应由一个工作包拥有，避免并行修改造成 expected 与实现互相复制。任何工作包
发现交易语义变化时，先补可复现测试并明确变更授权，不把行为变化混入清债提交。

## 6. 分层验证

每个代码或架构变更至少执行：

```powershell
python -m ruff check app backtest config core data integrations runtime_lifecycle src strategies strategy_library tests tests_support tools trading web
python tools\audit_maintainability.py
python tools\audit_complexity.py
python tools\perf_smoke.py
```

触及热路径、行情切片、缓存、状态机、净值、批量调度或 panel 路径时追加：

```powershell
python tools\hotpath_smoke.py
python tools\check_topn_slice.py --date 2025-05-16 --top 10
```

类型边界变化时执行：

```powershell
python -m mypy --config-file mypy-v1-contracts.ini
python -m mypy --config-file mypy-v1-progressive.ini
python -m mypy src/jshs
```

前端变化时执行：

```powershell
Set-Location web\frontend
npm run test:unit
npm run test:coverage:all
npm run build
```

工作包关闭前执行相关聚焦测试；阶段关闭和最终收口执行 full gate。单个控制台输出、部分测试通过或
dirty-worktree JSON 不能替代 QI-70 的正式证据。

## 7. 风险与应对

| 风险 | 应对 |
| --- | --- |
| 为覆盖率复制生产算法到测试 | expected 从规则和小型手算输入推导，review 禁止实现镜像 |
| 大量 snapshot 掩盖真实差异 | 只冻结稳定语义字段，时间戳/hash 用独立不变量验证 |
| 给死前端代码补测试 | 先做路由/引用可达性分类，不可达代码优先删除 |
| 拆文件导致调用或复制开销增加 | perf/hotpath/RSS 与调用计数作为同工作包门禁 |
| synthetic fixture 过度理想化 | 系统覆盖缺失、乱序、极值、矛盾配置和失败恢复 |
| coverage floor 被数字游戏污染 | 清单、排除项、原始计数和独立合同继续 fail closed |
| 外部验证状态被误读 | deferred 与 production certification 状态在 schema/UI/文档中分离 |
| 正式报告与被测代码不一致 | clean commit、起止身份、expected SHA 和 portable validator 四重绑定 |

## 8. 完成定义

只有同时满足以下条件，本计划才可关闭：

- QI-10 前端全源目标和核心工作流验证全部达到。
- QI-20 合成交易语义矩阵完整、确定、无在线依赖。
- QI-30 overall 和六组 coverage 达到已登记 next targets，门槛同步收紧。
- QI-40 四项债务指标达到关闭目标，硬红线保持为零，性能/RSS 不回退。
- QI-50 Artifact/Engine 合同无回潮，协议身份保持不变。
- QI-60 validator 能 fail closed，外部结论仍诚实标记为 deferred/not certified。
- QI-70 clean full-gate 报告通过独立 validator，最终 SHA 和工作树身份稳定。
- 所有当前事实、索引、债务和验证文档已同步；活动计划按规则删除。

任一目标未达到时，计划保持 active；不得因预算、时间或缺外部数据而把未完成的离线工程目标标记
为完成。真正依赖外部数据的事项保留为 deferred，不阻止离线工程计划按上述边界收口。
