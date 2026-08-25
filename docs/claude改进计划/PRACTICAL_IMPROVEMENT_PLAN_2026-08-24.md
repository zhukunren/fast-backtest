# JSHS 可执行改进计划

Status: PARTIALLY_IMPLEMENTED
Created: 2026-08-24  
Core timebox: 4 weeks, at most 17 engineering days  
Core staffing: 1 engineer, 0.5 maintainer day per week, 4 first-time-user review sessions
Execution scope: complete V1 workspace only

本计划是当前目录中唯一推荐执行的改进入口。原提案不修改
`docs/handbook.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、
`docs/PRODUCT_BOUNDARY.md`、`strategies/API.md` 或 `config/change-impact.json`
定义的现行合同。发生冲突时，以这些权威合同和机器验证规则为准。

### 2026-08-24 已批准的范围扩展

用户在评审后明确批准了一个分发架构切片，因此该切片不再受原提案“运行时合同不变”的限制：

- 27 个 Web 策略目录各自拥有独立 `config.ini` 和 `strategy.py`，不再引用根
  `strategy_library.*` module。
- 维护端 `tools/build_panel_parquet.py` 继续使用 TuShare token 获取正常上市 A 股列表和开放交易日，
  从 MySQL 构建 panel，并把 `stock_basic.csv`、`trade_calendar.csv` 写到 panel 同目录。
- curve/assess 运行时只读取本地股票列表和交易日历，不导入或调用 TuShare；缺少 sidecar 时 fail closed。
- 指数择时和基准行情改由 AkShare 获取；因此用户端无需 token，但需要网络或本地指数 fixture。

该切片的代码和文档已实现；首次使用者观察测试、required CI 和正式发布证据仍按后续阶段执行，不能
因本地测试通过而标为整个四周计划完成。engine、交易时点、成本、TopN、schema 和净值语义未改变。

### 2026-08-25 收口证据

- 固定 TopN 已使用真实回测产物通过：`2025-05-16`、`top=10`、结果 10 行。
- `full_quality_gate --profile quick` 本地通过；required CI 仍为 `not_run`，不能由本地门禁替代。
- 维护性审计通过：大文件 `48` 个、合计 `36,603` 行、超过 `1,200` 行文件为 `0`；预算未放宽。
- 复杂度审计通过：hard hotspot 为 `0`，advisory hotspot 为 `40`，excess 为 `139`。
- 两名首次使用者的 15 分钟观察测试仍为 `not_run`，因此计划状态继续保持 `PARTIALLY_IMPLEMENTED`。

## 1. 目标

本轮解决四个已经存在、且可以验证的问题：

1. 首次使用者虽然能在根 `README.md` 找到快速开始，但需要复制一份较长的完整配置示例，
   不容易区分“验证安装”“使用本地价格 fixture”“运行真实 panel”三种前置条件。
2. `tools/INDEX.md` 已经对 101 个 Python 文件完成分类，但根 README、策略工作流和工具索引之间
   仍需用真实用户任务验证入口是否足够清楚；工具总数本身不是本轮优化指标。
3. `tools/verify_changed.py` 已能按变更面规划最小充分验证，但需要以固定路径样例和首次使用者反馈
   验证输出是否清楚，再决定是否修改实现。
4. 分发用户不应持有维护者的 TuShare token；股票列表和交易日历应与 panel 一起本地化，指数行情
   使用无需 token 的 AkShare，Web 策略则应由各自目录独立拥有配置与源码。

### 成功标准

核心计划完成时必须同时满足：

- 两名未参与实现的使用者，在依赖已安装且没有 TuShare token 的前提下，仅依赖文档，
  均能在 15 分钟内完成本地价格 fixture smoke；测试过程记录开始时间、完成时间和阻塞点。
- 文档明确区分无数据库 smoke、真实 panel 回测和 Web 启动所需的不同前置条件，不把
  token-free 表述为完全断网运行；需要指数行情时明确说明 AkShare 网络依赖。
- 数据包包含 panel、`stock_basic.csv` 和 `trade_calendar.csv`；清空 `TUSHARE_TOKEN`/`TS_TOKEN` 后，
  runtime 测试证明股票池和日历不会调用 TuShare，AkShare 指数读取可独立工作。
- 27 个 checked-in Web 目录均声明 `module = strategy.py`，描述 SHA-256 与目录源码一致，迁移前后
  features/signals 等价。
- 快速开始使用不超过 20 行非注释本地覆盖配置；凭据只通过环境变量提供，示例不复制未修改的默认项。
- 仓库提供 `config/config.quickstart.ini` 作为最小覆盖示例；配置合同测试证明它与同场景完整覆盖
  的执行时点、engine、成本和交易约束一致。
- `backtest`、`validate`、`capabilities`、`fields`、`scaffold`、`check` 六个
  `tools/codex_strategy.py` canonical 命令和输出合同保持不变。
- 不移动、不删除现有工具入口；日常任务优先入口只通过文档和现有 `--help` 暴露。
- 不改变 engine id、默认 engine、交易时点、成本、TopN、panel、schema、artifact 或净值语义。
- 对七类固定路径样例（docs、config、authoring、framework、hotpath、web、generated_strategy），
  `verify_changed --paths ... --json-out ...` 均产生稳定、非空且符合 `change-impact` 的计划；
  unknown 路径继续 fail closed。
- 迁移等价性测试覆盖全部 27 个 Web 策略的 features/signals；panel manifest 中声明的两个
  sidecar 具备可验证的文件名和 SHA-256，发布中断时 runtime fail closed。
- 所有实际改动均通过 `python tools/verify_changed.py --execute` 路由出的本地门禁，required CI 通过。

本轮不使用“综合评分从 5.1 提升到 9.1”、文件数量、配置 section 数量或健康分数作为验收标准。

## 2. 硬边界

以下事项不进入四周核心计划：

- 不删除或归档 `projects/engine_v2`、`projects/engine_v3`。它们是否退役需要独立产品决策。
- 不把 `legacy` 重命名为 `simple`，不把默认 engine 切换到 `broker`。各 engine 结果不要求一致。
- 不把 14 个配置 section 合并成新的四 section schema。底层 typed config 和校验边界保持不变。
- 不新增 `tools/common/`、第二套策略 CLI 或薄 wrapper 来复制现有命令语义。
- 不重排 2,000 余测试用例到 L1/L2/L3/L4 目录；只有测量表明现有路由不足时才调整测试组织。
- 不把 Python 进程内的导入白名单、AST 检查或超时包装称为沙箱。
- 不在普通 PR 中更新 canonical 性能 baseline、冻结输入或研究证据。
- 不建设配置向导、架构图生成器、健康评分或开发者仪表板。

这些边界防止本轮“体验改进”悄然变成回测语义迁移或第二套产品实现。

## 3. 实施路线

每个阶段对应独立 PR。前一阶段的退出条件未满足时，不启动下一阶段的代码修改。

### Phase 0：冻结基线和任务样例

Timebox: 2 engineering days  
PR type: docs / evidence only

任务：

1. 记录 Git commit、工作树状态、Windows/Python 版本和依赖安装方式。
2. 记录 `tools/INDEX.md` 的当前入口分类，不用文件数量推导用户复杂度。
3. 运行测试收集但不执行测试，保存 collected case 数和 collection errors：

   ```powershell
   python -m pytest --collect-only -q -p no:cacheprovider
   ```

4. 为七类固定路径生成结构化验证计划：

   ```powershell
   $baselineRoot = "output/tools/improvement_baseline/20260824"
   New-Item -ItemType Directory -Force $baselineRoot | Out-Null
   python tools/verify_changed.py --paths README.md --json-out "$baselineRoot/docs.json"
   python tools/verify_changed.py --paths config/config.example.ini --json-out "$baselineRoot/config.json"
   python tools/verify_changed.py --paths tools/codex_strategy.py --json-out "$baselineRoot/authoring.json"
   python tools/verify_changed.py --paths app/runtime_bootstrap_service.py --json-out "$baselineRoot/framework.json"
   python tools/verify_changed.py --paths backtest/panel_native/selection.py --json-out "$baselineRoot/hotpath.json"
   python tools/verify_changed.py --paths web/strategy_library/bulk_0215_rsi_reclaim/config.ini --json-out "$baselineRoot/web.json"
   python tools/verify_changed.py --paths web/strategy_library/bulk_0215_rsi_reclaim/strategy.py --json-out "$baselineRoot/generated_strategy.json"
   ```

5. 让一名首次使用者按当前 README 完成以下任务并记录时间、误解和中断点：
   安装后 smoke、找到策略 backtest 命令、找到 Web 启动命令、说明真实 panel 的前置条件。
6. 形成一页 baseline 摘要，包含命令、返回码、报告路径和 commit；不提交凭据、绝对数据路径或缓存。

退出条件：

- baseline 命令可重复执行；五类验证计划都有明确 rule、gate 和 authority docs。
- 首次使用测试记录的是观察事实，不用主观分数代替。
- 已指定后续 PR owner 和 review 人。

若当前 README 已让首次使用者无阻塞完成全部任务，Phase 1 只修正事实错误和冗余配置，不新增文档层级。

### Phase 1：收敛快速开始和本地配置

Timebox: 4 engineering days  
PR type: docs + configuration example

任务：

1. 在根 `README.md` 保留一个短快速开始，并明确分成：
   “验证安装与本地价格 smoke”和“使用真实 panel 运行 V1”。
2. 保留 `config/config.example.ini` 作为完整安全覆盖示例；提供
   `config/config.quickstart.ini` 这个不超过 20 行非注释项的 quickstart override，复制后仍命名为
   `config/config.local.ini`。
3. quickstart override 只包含相对默认值确实需要改变的路径、策略或场景参数；
   `TUSHARE_TOKEN`、`TS_TOKEN`、`MYSQL_PASSWORD` 不写入文件。
4. 添加配置等价性测试：在清空相关环境变量后，最小 override 与同场景完整 override
   生成相同的相关 `AppConfig` 字段；测试必须覆盖执行时点和 engine 未改变。
5. 统一 README、公共发行文档和 handbook 中对 token-free smoke、本地 sidecar、AkShare 和 panel
   数据包的表述。
6. 示例只描述稳定状态、退出码和产物位置，不写固定收益率或固定性能数字。

验证：

```powershell
python tools/verify_changed.py
python tools/verify_changed.py --execute
```

配置路径会按 `config/change-impact.json` 追加配置合同和 offline smoke。该 smoke 必须在清空
`TUSHARE_TOKEN`/`TS_TOKEN` 后完成；若需要真实指数而网络不可用，应记录为 AkShare 网络环境阻塞，
不能回退到 TuShare 或伪造通过。required CI 仍必须通过。

退出条件：

- 两名首次使用者都能说明维护端何时需要 token/MySQL，以及运行端何时需要三文件数据包和 AkShare。
- 两名使用者均在 15 分钟内完成本地价格 smoke。
- 最小 override 测试证明 engine、执行时点、成本和交易约束未漂移。
- docs、config 和 public-release 相关链接/卫生测试通过。

达到这些条件后，可直接跳到 Phase 4；不要为了填满四周而新增统一 CLI 或配置向导。

### Phase 2：验证日常命令发现体验

Timebox: at most 3 engineering days  
Start condition: Phase 1 用户测试仍出现命令选择错误  
PR type: docs first; CLI help only if evidence requires

任务：

1. 根据 Phase 0/1 的实际误解点，调整 `tools/INDEX.md` 顶部任务表和根 README 链接。
2. 日常策略开发只推荐 `tools/codex_strategy.py backtest`；
   `agent_strategy_backtest.py` 和 smoke 工具继续清楚标为 worker/gate。
3. 如果 Windows `--help` 输出存在可复现编码问题，只修复输出编码和帮助文字，不改变参数或 JSON schema。
4. 只有文档仍不能消除同一误解时，才修改既有入口的帮助信息；不创建新的 dispatcher。

验证：

- 仅文档改动：执行 docs contract 路由。
- 改动 `codex_strategy.py`、authoring 文档或帮助合同：必须运行
  `python tools/llm_authoring_gate.py` 及规划器追加的定向测试。
- 六个 canonical 命令的 `--help` 和结构化测试全部通过。

退出条件：

- 两名首次使用者对“单策略生产、批量回测、变更验证、数据构建、Web 启动”五个任务至少答对四个首选入口。
- 没有新增平行命令语义，旧命令和文档链接继续有效。

### Phase 3：改善变更验证反馈

Timebox: at most 5 engineering days  
Start condition: Phase 0 报告证明现有输出无法直接定位 rule、gate、阻塞或 authority doc  
PR type: governance

2026-08-24 已确认并修复一个进入条件：默认工作树会收到 Git 对中文路径的 C 风格转义，
旧收集逻辑未还原该路径，因此把 `docs/claude改进计划/**` 误判为 unknown。当前
`tools/verify_changed.py` 强制使用稳定的 Git quoted path 形式并解码 UTF-8 八进制转义，
`tests/test_verify_changed.py` 已覆盖该行为；显式 `--paths` 与默认工作树收集都能命中
documentation rule。Phase 3 剩余项仍是重复耗时记录和完整 required CI，不得以本地定向测试替代。

任务：

1. 为非 ASCII 路径及 docs、config、authoring、framework、hotpath、web、generated_strategy、unknown
   路径补齐结构化路由测试。
2. 如确有缺口，改进 `verify_changed.py` 的摘要，使其明确显示：命中的 rule、将执行的 gate、
   不能自动执行的手工项、失败命令和 authority docs。
3. 保持 JSON schema 向后兼容；如必须升级 schema，先添加 reader 兼容和契约测试。
4. 不通过删除 required gate 来缩短时间；本阶段优化的是可诊断性和重复执行，而不是承诺任意“一分钟测试”。
5. 记录规划命令的五次重复耗时中位数；改动后不得比 Phase 0 基线回退超过 10%。

验证：

```powershell
python -m pytest tests/test_verify_changed.py -q -p no:cacheprovider
python tools/verify_changed.py --paths tools/verify_changed.py
python tools/full_quality_gate.py --profile quick
```

`verify_changed.py` 和 `change-impact` 属于治理面；最终 required CI 不能由本地 quick profile 替代。

退出条件：

- 八类固定路径测试全部通过，unknown 仍 fail closed。
- 输出能直接说明下一条命令和失败归属。
- 规划耗时符合上述预算，required gate 集没有减少。

### Phase 4：稳定、复测和关闭

Timebox: 3 engineering days  
PR type: closeout

任务：

1. 在一个新 checkout 或公共导出候选中重复 Phase 1 用户路径，避免本机缓存掩盖缺失步骤。
2. 复跑七类 `verify_changed --paths` 样例并保存最终 JSON。
3. 运行迁移等价性、sidecar 篡改/缺失和 Web 合同专项测试。
4. 在没有本地 `merged_signals.csv` 时，`verify_changed --execute` 将 TopN 标记为人工环境项并保留命令，
   不把缺少真实输入误报成代码失败；有输入时仍执行固定日期 TopN gate。
5. 运行当前工作树的 `python tools/verify_changed.py --execute`，并等待 required CI。
6. 把每项成功标准标为 `pass`、`fail` 或带原因的 `not_run`；不得用主观评分补齐失败项。
7. 记录未完成事项及 owner。计划完成后从活动文档索引撤下，实施证据保留在 PR、CI 和 Git 历史中。

退出条件即本计划第 1 节全部成功标准。任何 engine、交易结果或 canonical artifact digest 变化都视为
越界回归，必须恢复原语义或拆到独立批准的项目中处理。

## 4. 排期与资源

| 周 | 交付 | 工程日预算 | 决策点 |
| --- | --- | ---: | --- |
| Week 1 | Phase 0；启动 Phase 1 | 5 | 基线是否证明存在真实上手问题 |
| Week 2 | 完成 Phase 1 和两次用户测试 | 4 | 达标则跳过 Phase 2/3 |
| Week 3 | 条件执行 Phase 2；启动 Phase 3 | 5 | 是否有实现级 CLI/验证缺口 |
| Week 4 | 条件完成 Phase 3；Phase 4 | 3 | 关闭或记录明确未完成项 |

总工程预算上限为 17 天，不自动消耗全部预算。维护者每周安排半天 review；两名首次使用者各参加
两次不超过 45 分钟的观察测试。若 Phase 1 已满足核心成功标准，计划应在 2 周内提前关闭。

## 5. 可选安全工作流

不可信 Web 策略执行只有在产品明确要求接收非可信代码时才单独立项，不属于四周核心计划。

立项前必须先写 threat model，明确攻击者、资产、部署环境和可接受能力。实现边界至少包括：

- 独立进程或容器，不与 Web 进程共享 Python 解释器。
- 只读源码和行情挂载、每次运行独立可写输出目录。
- 默认禁网，不注入 TuShare/MySQL/Web token 等宿主凭据。
- CPU、内存、wall-clock、子进程数量和输出体积限制。
- 固定 request/result schema，拒绝任意宿主路径和任意命令。
- 超时后清理完整进程树；保留审计事件和不可变输出身份。
- 使用文件读取、网络访问、环境变量读取、无限循环和子进程逃逸等负向测试验证边界。

AST/静态检查和人工 review 只能作为纵深防御，不能替代上述隔离。PoC 建议单独安排 1 至 2 周；
正式产品化工期必须在 PoC 和部署环境确定后重新估算。

## 6. 延后决策的进入条件

### V2/V3 退役

只有同时确认无 owner、无独立用户、无发布责任且已有可恢复 tag/release 后，才可创建单独退役 PR。
该 PR 必须更新公开发行边界、项目索引和独立项目文档；“主 V1 不依赖”本身不足以证明是死代码。

### Engine 命名或默认值

必须单独定义迁移版本、兼容 alias、artifact/protocol 身份和回退周期，并在相同 engine、config、data
条件下保留基线。由于 `legacy` 与 `broker` 不要求数值一致，默认切换属于行为变更，不属于清理。

### 配置 schema 重构

只有最小 override 和文档仍无法通过用户测试时，才考虑新 schema。进入前必须完成所有字段映射、
旧配置 round-trip、敏感字段策略、resolved config 对比和弃用周期设计。

### 仪表板、向导和架构可视化

只有存在明确用户、使用频率和维护 owner 时才立项。它们不得以主观健康分数替代现有结构化 gate。

## 7. 风险与处置

| 风险 | 发现方式 | 处置 |
| --- | --- | --- |
| 文档与实现再次分叉 | docs contract、用户测试 | 从实现和 authority docs 修正文档，不增加另一份解释 |
| 最小配置意外改变语义 | `AppConfig` 等价性测试 | 恢复字段或默认值；不放宽 config validator |
| 为减少工具数量引入第二套入口 | authoring gate、review | 删除新 wrapper，回到现有 canonical 入口 |
| 分发用户仍被隐式要求 TuShare token | 清空 token 的 smoke、导入审计 | runtime fail closed 到本地 sidecar；不恢复在线 TuShare fallback |
| AkShare 网络不可用导致指数策略失败 | 实际指数读取、错误日志 | 明确网络前置条件或提供本地指数 fixture；不静默换数据源 |
| 治理工具修改削弱 required gate | route tests、full quick、CI | 恢复原 gate 集并修复兼容性 |
| 四周内工作膨胀 | 每阶段 start condition | 跳过无证据支持的阶段，延后项独立立项 |

## 8. 每个 PR 的统一完成定义

每个 PR 都必须满足：

- 变更范围与本阶段一致，没有顺手改 engine、交易语义或数据合同。
- 文档中的命令在 Windows PowerShell 下可直接执行，路径和文件真实存在。
- `python tools/verify_changed.py` 的计划已审阅，`--execute` 的自动 gate 已完成。
- 新增或修改的结构化输出有契约测试；文件列表和报告输出保持确定性排序。
- 不提交 token、密码、本机绝对数据路径、缓存或运行产物。
- PR 描述记录命令、返回码、未运行项、环境前置条件和回退方式。
- required CI 通过；本地 quick/perf 诊断不冒充正式性能或发布证据。

本计划的回退单位是独立 PR。engine 与交易语义没有变化；已批准的数据源切片需要把 runtime reader、
builder sidecar、Web 目录所有权、依赖和文档作为同一回退单元。正常 Git revert 和现有 CI 证据足以
恢复前一状态，不需要全仓删除脚本。
