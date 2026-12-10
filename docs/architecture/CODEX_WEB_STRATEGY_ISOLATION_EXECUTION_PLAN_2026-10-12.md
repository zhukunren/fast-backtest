# Codex Web 策略生产隔离与源码保密：P0–P7 执行计划

Status: LOCAL_REAL_EVIDENCE_PASS / FULL_VALIDATION_PAUSED
Authority: implementation-plan (proposed, not current behavior)
Created: 2026-10-12
Last verified: 2026-11-14 (current-source native and isolation suites passed; full validation paused by user)
Baseline commit: `78673cc2`

2026-11-14 保存断点：当前源码真实模型套件 **8 passed**，完整真实隔离专项 **54 passed**，
已保存个人产物重新加载后的隔离回放 **1 passed**。8 份模型报告的起止源码身份均为
`c2cac55de7506b2c3ec1ddd7ea8c99399be2e2ad39a8b5308e812b04325b5113`，与保存前工作区匹配。
普通 worker 的连接丢失按执行失败处理，保持维护互斥至协调端完成回收；过期租约检查不续租、不
因清理读取而提前修改父状态，用户取消仍独立处理。完整门禁第 12 轮按用户要求暂停，未标记通过。
本记录不把个人产物目录/批量/缓存/导出、托管认证和普通用户上线记为完成。

2026-11-13 接续：普通库 worker 已接通启动前持久登记、父 EOF/租约失效/强制退出清理及准入恢复。
schema 2 由父进程提供 worker 标识，真实 Docker 复测修复并验证了 Windows 启动器 PID 差异；
清理确认保留并发 worker 的记录，未确认前继续阻止维护/准入。当前源码模型复验前两项已通过，
第三项发现旧测试仍导入已删除的 `execute_research`；已迁往现行 `codex_service.execute_run`，
完整当前源码复验与质量报告仍须完成。证据保留在 `output/tools/refactor_closeout_20261113/`。
本节不把目录/批量/缓存/导出、团队托管认证或普通用户上线记为通过。

用户于 2026-10-12 授权开始执行，并选择本机 Docker Desktop 作为隔离验证环境，
随后完成官方 SDK OAuth 登录。首批已实现公开资料投影、身份与任务归属、容器计算边界和
基础 panel 的真实 SDK 闭环；P0–P3 的逐项状态及接续证据见第 10–11 节。P4 已开始接入高级能力，
当前普通账号新建/重跑仍未开放；本人已有的合格隔离任务可保存。P6 已接通原生工具、异步作业与页面操作，
P4/P5 仍有高级能力及批量/缓存等前置项，P7 正在完整验收。未勾选项仍需相应实施或完整证据。

当前实现事实仍以 [当前架构](CURRENT_ARCHITECTURE.md)、[运行手册](../handbook.md)、
[产品边界](../PRODUCT_BOUNDARY.md) 和 [验证合同](../validation/pydantic.md) 为准。
本文是本次隔离改造后续执行与交接的项目内入口；不覆盖其他计划的状态或既有授权范围。

## 1. 目标、固定决定与范围

目标是在用户只能通过受控 Web 服务使用策略生产功能的前提下，保护项目源码、内部设计与凭据，
限制用户修改产品代码，并尽量保留 Codex 的规划、编写、实验、调试、回测分析和持续迭代能力。

1. 保留官方 Python SDK；规划基线为 `openai-codex==0.160.0`，使用发行包配套的固定 CLI。
   后端通过 SDK 控制本地 App Server；P6 使用固定版本包内底层 client 接入原生 dynamicTools，
   配置业务命名空间仅直接调用并保持宿主执行关闭。只有明确的必要能力缺口才评估升级或独立协议客户端。
2. 浏览器只访问业务 API。身份、租户、预算、工作目录、工具配置和运行权限由后端决定；
   用户不能通过原始 JSON-RPC、任意路径或权限参数控制 App Server。
3. Codex 只得到公开作者合同与本人策略资料。私有仓库、内部实现、Git 历史、配置和凭据
   不进入模型上下文，也不进入候选代码可读取的环境。公开包是作者接口，不交付私有回测引擎。
4. 所有用户 Python 从首次导入、实例化和编译开始在沙箱执行。可信侧只接收经校验的
   声明和数据，不直接 import/exec 用户策略，不反序列化用户 Python 对象。
5. 复用既有 RuntimeHost、共享 IR、交易引擎与产物发布机制。只改变执行边界，
   不新建另一套成交、费用、持仓、净值或择时语义。
6. 用户产物独立存储，核心部署不可变；保存、普通重跑、批量回测、缓存重建和导出
   全生命周期保持不可信身份。可信身份由部署方登记，客户端不能自报。
7. 后端拥有固定条件、真实绩效、达标判定、预算、取消和发布权；Codex 负责策略修改。
   保留同一策略持续迭代，不默认引入 campaign、promotion 或 sealed validation。
8. 首版保留一个可信协调端和现有 SQLite 租约机制；远端 worker 不直接挂载或写入控制数据库。
   不把本次任务扩展为数据库迁移、分布式调度、前端重写或回测引擎替换。
9. 当前开发环境为 Windows；不可信执行倾向独立 Linux VM/worker 和每任务隔离单元。
   具体隔离实现与资源在 P0 核实，真实隔离测试在 P2 完成；缺环境不能退回宿主直接执行。
10. 模型能力通过受控工具逐步恢复。原生 shell 不直接在 SDK 宿主启用；
    只有确认执行环境与仓库、账号凭据隔离后才评估原生终端。

边界说明：Web 限制保证的是受控服务入口，不能保证用户不以脚本模拟网页请求；
提示词不构成权限边界。公开接口与回测行为仍会透露必要业务语义，不能承诺零信息推断。
用户自己的策略源码是否可下载由所有者权限与产品政策决定，与保护项目源码分开管理。

## 2. 已核查的当前落点

- [SDK worker](../../web/domains/codex/execution/sdk_worker.py) 使用 `read_only`、`deny_all`、关闭工具和 `ephemeral` 会话，
  主要返回结构化源码；这不是候选 Python 的隔离环境。
- [Web 作者合同](../../web/domains/codex/requests/contract.py) 的 `authoring_prompt()` 注入 API、能力地图、完整参考代码与模板；
  提示允许的部分内部 import 与 [策略 API 合同](../../strategies/API.md) 的唯一公共入口要求存在差异。
- [Codex 服务](../../web/domains/codex/service.py) 的 `_backtest()` 以项目根目录启动子进程并复制环境；
  `_paths()` 将候选写入仓库 generated 目录，`install_run()` 再通过现有维护服务安装。
- [策略加载器](../../strategies/strategy_loader.py)、[descriptor](../../strategies/descriptor.py) 和
  [StrategyPlan](../../strategies/protocol.py) 在加载、编译时处理实际 Python 对象与 callable。
- [决策执行器](../../backtest/engines/decision_program_executor.py) 在特征与信号之间执行框架市场阶段；
  不能用一个不区分阶段的 RPC 替代整段流水线。
- [目标仓位上下文](../../backtest/target_weight/context.py) 与 [逐日 runner](../../backtest/target_weight/runner.py)
  使用真实账户反馈；隔离后仍需逐日交互。
- [敏感请求鉴权](../../web/request_security.py) 使用本机或管理员 token；
  [任务租约](../../web/tasks/lease.py) 的 owner_token 是执行者所有权，不是普通用户身份。
- [当前架构](CURRENT_ARCHITECTURE.md) 保留了历史 Web27 未完成、资源不足和性能对照证据，
  不能把历史 L21 门禁视作本次改造已通过。

## 3. 顺序、依赖与里程碑

默认执行顺序：`P0 -> P1 -> P2 -> P3 -> P4 -> P5 -> P6 -> P7`。
已按用户授权开始执行首批 P0–P3；每次接续先核对工作树与第 10 节的实际证据和剩余任务。

- **P0：冻结边界与能力清单**。依赖：起点。阶段结果：明确合同，尚不开放普通用户。
- **P1：先收紧源码、凭据与用户入口**。依赖：P0。阶段结果：模型侧保密边界建立；执行隔离仍未完成。
- **P2：实现真实的策略执行沙箱**。依赖：P0；使用 P1 的公开作者包。阶段结果：第一次加载 Python 就在隔离边界内。
- **P3：接通普通策略的完整回测闭环**。依赖：P1 + P2。阶段结果：内部试点：rule/factor/panel 基础路径。
- **P4：补齐现有高级策略能力**。依赖：P3。阶段结果：合法能力组合均有隔离实现与真实消费者。
- **P5：封闭保存、重跑和缓存旁路**。依赖：P3；完整发布需 P4。阶段结果：内部端到端安全生产闭环。
- **P6：恢复 Codex 的策略研究能力**。依赖：P1–P5。阶段结果：可持续对话、编辑、实验与主动迭代。
- **P7：完整验收与受控上线**。依赖：P1–P6。阶段结果：全部必须证据通过后开放普通用户。

- **M1（P3 完成）**：内部基础策略的 SDK 生成、隔离真实回测和反馈闭环。高级能力及普通用户发布尚未完成。
- **M2（P5 完成且 P4 通过）**：高级合法能力、用户归属、保存和重跑均闭合，具备完整内部生产流程。
- **M3（P7 完成）**：SDK 交互增强、真实隔离、金融 exact、性能与发布证据通过后，才开放普通用户。

## 4. 工作包

每个工作包先读指定 owner 及其调用者；文件列表是定位范围，不要求机械修改全部文件。
拟新增文件必须有实际消费者，并在首次实施时登记验证路由、模块清单及导入边界。
若现有 owner 已变化，从真实调用链定位并更新任务卡，不能恢复已退役入口。

### P0 — 冻结边界与能力清单

**状态**：`AUDIT_BASELINE_CAPTURED`。
**依赖**：起点。
**阶段结果**：明确合同，尚不开放普通用户。

确定要保护的内容、必须保留的策略能力与真实验收基线，避免把隔离做成另一套回测系统。

**现有文件落点**

- [web/codex-sdk-requirements.txt](../../web/codex-sdk-requirements.txt)
- [web/domains/codex/requests/contract.py](../../web/domains/codex/requests/contract.py)
- [strategies/api.py](../../strategies/api.py)
- [strategies/API.md](../../strategies/API.md)
- [strategies/descriptor.py](../../strategies/descriptor.py)
- [strategies/protocol.py](../../strategies/protocol.py)
- [docs/architecture/CURRENT_ARCHITECTURE.md](../../docs/architecture/CURRENT_ARCHITECTURE.md)

**拟新增或产出**

能力覆盖清单、执行入口清单、保密内容清单、固定对照协议。正式实施时归入 docs/architecture，并同步 docs/README.md。

**任务**

- [x] **P0.1** 清点全部执行入口：Codex 生成、静态校验、import、构造、编译、hook、缓存重建、安装后重跑和普通策略运行。用户 Python 从第一次加载起就属于不可信执行。
- [x] **P0.2** 划分公开作者合同与私有实现；核对 strategies.api 导出的 loader、compiler、QuoteStore 等运行时对象，不把整个模块及依赖闭包直接打包给用户。修正 Web 提示允许内部 import 与公共 API 文档不一致的问题。
- [x] **P0.3** 冻结能力矩阵：rule/factor/panel 是作者组织方式；panel/single/fixed_rebalance 是执行模式。按引擎注册表保留实际合法组合，另列 target_weight、择时、板块、PIT、横截面、风控和自定义 kernel。
- [x] **P0.4** 保存当前提交、SDK/CLI 版本、依赖与代表性策略输入；复用只读历史证据但不把旧门禁当新验收。部署假设是可信控制面加独立 Linux 沙箱 worker；先核实虚拟化、可用资源与网络条件。

**验收标准**

- [x] **P0-G1** 每个候选代码入口都有明确的可信级别和未来隔离归属。
- [ ] **P0-G2** 公开包的每个接口均有现有调用者或可运行示例；未支持能力不能宣称就绪。
- [x] **P0-G3** 基线、资源缺口与既有性能欠账分开登记。

**实施后的验证**

- 只读盘点；本轮不执行回测或测试。实施时先运行 python tools/verify_changed.py 规划验证。

### P1 — 先收紧源码、凭据与用户入口

**状态**：`BASELINE_IMPLEMENTED / PARTIAL`。
**依赖**：P0。
**阶段结果**：模型侧保密边界建立；执行隔离仍未完成。

使后续能力增强不会把仓库、宿主环境或其他用户内容带入 Codex。

**现有文件落点**

- [web/domains/codex/requests/contract.py](../../web/domains/codex/requests/contract.py)（规划基线约第 385 行；实施时以函数名定位）
- [web/domains/codex/execution/sdk_worker.py](../../web/domains/codex/execution/sdk_worker.py)
- [web/domains/codex/execution/sdk_process.py](../../web/domains/codex/execution/sdk_process.py)
- [web/domains/codex/routes.py](../../web/domains/codex/routes.py)
- [web/domains/codex/service.py](../../web/domains/codex/service.py)
- [web/request_security.py](../../web/request_security.py)
- [web/tasks/store.py](../../web/tasks/store.py)
- [web/frontend/src/features/codex/CodexPage.vue](../../web/frontend/src/features/codex/CodexPage.vue)

**拟新增或产出**

拟新增 web/strategy_artifact_store.py、web/domains/codex/requests/result_projection.py；公开作者包按 P0 清单构建，目录在实施前登记到模块清单。

**任务**

- [ ] **P1.1** 提取可公开作者包：接口类型、必要的纯工具函数、合规模板、字段/能力说明与可操作错误码；只有公开依赖能进入包。私有 kernel 的实现保留在可信运行时，以受限声明调用。
- [ ] **P1.2** Codex 工作目录与用户候选存储移出仓库；SDK 进程使用最小环境白名单与专用配置，关闭宿主 skill/plugin 自动发现。账号凭据、会话记录和可执行草稿分开保管。新增面向用户会话不恢复曾含内部文档的历史。
- [x] **P1.3** 增加用户 principal 与任务/策略归属；进程租约 owner_token 不承担用户鉴权。普通用户的运行、查询、取消、下载与保存全部校验归属，管理 token 与账号登录只给运维。
- [x] **P1.4** 建立模型反馈、用户结果、运维诊断三种投影。禁用原始 summary/异常栈/路径/配置直通；允许返回候选自身的错误行与诊断代码。检查其他 config/log/run-event API 也不能成为旁路。

**验收标准**

- [ ] **P1-G1** 公开包及模型上下文不含私有实现、配置或凭据。
- [x] **P1-G2** 用户 A 不能列举、读取、取消或保存用户 B 的任务/策略；用户不能访问管理操作。
- [x] **P1-G3** 现有固定条件、指标判定、达标停止及取消行为保持。此阶段不能声称候选 Python 已安全。

**实施后的验证**

```powershell
python -m pytest web/tests/test_codex_routes.py web/tests/test_codex_service.py -q
```

- 扩展公开包导出、提示内容和跨用户 API 用例；替换旧的完整内部参考注入断言为完整公开能力覆盖断言。

- 作者公共面发生变化时运行完整 tools/llm_authoring_gate.py，不删减原覆盖。

### P2 — 实现真实的策略执行沙箱

**状态**：`BASELINE_IMPLEMENTED / PARTIAL`。
**依赖**：P0；使用 P1 的公开作者包。
**阶段结果**：第一次加载 Python 就在隔离边界内。

提供可验证、可取消、有资源预算的 worker；沙箱里没有私有引擎。

**现有文件落点**

- [web/domains/codex/execution/backtest_worker.py](../../web/domains/codex/execution/backtest_worker.py)
- [web/domains/codex/service.py](../../web/domains/codex/service.py)（规划基线约第 130 行；实施时以函数名定位）
- [web/backtest_queue.py](../../web/backtest_queue.py)
- [web/tasks/progress.py](../../web/tasks/progress.py)
- [web/tasks/lease.py](../../web/tasks/lease.py)
- [app/runtime_resources.py](../../app/runtime_resources.py)

**拟新增或产出**

拟新增 strategy_isolation/protocol.py、client.py、supervisor.py、worker.py 与独立镜像构建；部署包分离控制面和公开计算环境。新增模块先登记 config/change-impact.json 与 config/module_inventory.json。

**任务**

- [x] **P2.1** 建立独立执行服务。首版采用独立 Linux VM/worker 与每任务 OS 隔离单元，固定镜像、无 root 权限、不挂仓库/宿主 home/Docker socket；具体隔离实现须通过真实环境验证，不能以普通 subprocess 替代。
- [x] **P2.2** 所有候选 import、类构造、元数据求值、自定义 kernel、hook、reset 和依赖加载都在沙箱内；可信侧只解析有大小上限的纯数据声明，不反序列化 Python 对象。
- [x] **P2.3** 定义版本化协议：任务/候选 ID、调用序号、声明与数据请求、特征/信号/目标权重、结构化诊断。JSON 控制消息加有类型和体积限制的批量数组载荷；禁止 pickle/cloudpickle、object dtype、任意模块名和任意服务端路径。
- [ ] **P2.4** 最小环境、默认无外网、CPU/内存/PID/磁盘/输出/时间限额；取消销毁本任务执行单元。控制面保留资源预算和租约，远端仅拿任务范围的令牌，不能直接写控制数据库。断联、超时、OOM 均失败且禁止发布。
- [ ] **P2.5** 先用受控 fixture 验证协议和恶意代码，再接真实行情。资源统计必须覆盖引擎、IPC、沙箱与解码，不把 RPC 客户端内存当总消耗。

**验收标准**

- [x] **P2-G1** 在模块顶层即执行文件/凭据/网络探测的候选无法接触私有资产。
- [ ] **P2-G2** 无限循环、进程爆炸、巨量输出、内存耗尽、父进程退出和链路中断均可回收，无其他用户进程受影响。
- [x] **P2-G3** 未知协议/字段/数据类型 fail closed，恶意解码输入不进入私有引擎。没有可用隔离宿主时标记待验，禁止降级执行。

**实施后的验证**

- 拟新增 tests/test_strategy_isolation_protocol.py 与 tests/test_strategy_isolation_runtime.py。

- 协议单测之外必须运行真实隔离环境集成用例；mock worker 不能证明隔离有效。

- 沿用 web/tests/test_task_coordinator.py、web/tests/test_codex_service.py 的取消及资源测试。

### P3 — 接通普通策略的完整回测闭环

**状态**：`M1_BASIC_PASS / PARTIAL`。
**依赖**：P1 + P2。
**阶段结果**：内部试点：rule/factor/panel 基础路径。

让 Python 策略在沙箱计算，可信引擎保持现有市场处理、交易和绩效语义。

**现有文件落点**

- [strategies/strategy_loader.py](../../strategies/strategy_loader.py)
- [strategies/descriptor.py](../../strategies/descriptor.py)
- [strategies/protocol.py](../../strategies/protocol.py)
- [strategies/plan_lowering.py](../../strategies/plan_lowering.py)
- [app/runtime_bootstrap_service.py](../../app/runtime_bootstrap_service.py)
- [app/backtest_session_service.py](../../app/backtest_session_service.py)
- [backtest/engine_batch.py](../../backtest/engine_batch.py)
- [backtest/engines/decision_program_executor.py](../../backtest/engines/decision_program_executor.py)
- [tools/agent_strategy_backtest.py](../../tools/agent_strategy_backtest.py)

**拟新增或产出**

拟新增 strategies/isolated_descriptor.py 与可信 StrategyExecutionPort 适配；一个合同、同一金融执行链，使用显式信任来源选择执行后端，不做异常 fallback。

**任务**

- [x] **P3.1** 增加显式策略执行端口。沙箱返回纯数据声明；可信侧重验后构造既有 descriptor-owned plan，计划中的调用由平台实现的 RPC 代理承接，不能携带用户 callable、ModuleType 或任意序列化对象。
- [x] **P3.2** 保持阶段顺序：可信行情/PIT → 沙箱 compute_features → 可信市场特征与横截面变换 → 沙箱 compute_signals → 可信 finalization、预检、稳定 TopN、交易、费用与净值。不能把两个作者 hook 合并成忽略框架中间阶段的回调。
- [ ] **P3.3** 复用 RuntimeHost、共享 IR 和现有交易引擎。白名单标准算子由可信注册表编译；自定义 Python 计算节点留在沙箱。用户声明 native/parallel_safe 不产生信任，不把所有现有图降为 opaque。
- [x] **P3.4** 所有返回数组检查 dtype、shape、键/行序、只读输入、有限排序值和禁止覆盖列；保持现有因果性门禁。沙箱机制保护系统权限，不自动证明财务因果性。
- [x] **P3.5** 由可信服务计算并保存 summary，再给模型投影。模型和沙箱不能写指标、费用、执行配置或 qualified。将现有生成—校验—回测—反馈循环接到这个执行端口。

**验收标准**

- [x] **P3-G1** 从加载到信号计算，可信引擎进程不执行任何候选 Python。
- [ ] **P3-G2** 同一固定输入下，特征、raw signal、TopN、订单/成交、持仓、现金、NAV 和指标逐项 exact；只比较最终收益不够。
- [x] **P3-G3** 故意未来引用、乱序、OHLCV 覆写、非法排序值和伪造 summary 均无效。
- [x] **P3-G4** 最小真实 SDK 生成—回测—反馈闭环通过；普通用户发布仍未开放。

**实施后的验证**

```powershell
python -m pytest tests/test_panel_native_contracts.py tests/test_market_panel_contract_matrix.py tests/test_panel_native_portfolio_parity.py web/tests/test_codex_service.py -q
```

- 扩展 tests/test_codex_strategy_runtime.py，保留六个 canonical 命令；新增隔离端口一致性测试。

- 运行完整作者门禁；通过规划器运行 perf_smoke.py --quick 与 hotpath_smoke.py --quick，结果仅证明测量链。

### P4 — 补齐现有高级策略能力

**状态**：`IMPLEMENTING / FIXTURE_CONSUMERS_PASS`。
**依赖**：P3。
**阶段结果**：合法能力组合均有隔离实现与真实消费者。

避免为了隔离而把 Codex 限制成少数简单指标模板。

**现有文件落点**

- [strategies/authoring/requirements.py](../../strategies/authoring/requirements.py)
- [strategies/advanced.py](../../strategies/advanced.py)
- [strategies/point_in_time.py](../../strategies/point_in_time.py)
- [strategies/portfolio.py](../../strategies/portfolio.py)
- [backtest/engines/decision_program_executor.py](../../backtest/engines/decision_program_executor.py)
- [backtest/target_weight/context.py](../../backtest/target_weight/context.py)
- [backtest/target_weight/runner.py](../../backtest/target_weight/runner.py)
- [web/domains/codex/requests/contract.py](../../web/domains/codex/requests/contract.py)

**拟新增或产出**

在同一隔离协议中扩展具名 hook 与账户快照消息；不新增另一套择时、组合或净值实现。

**任务**

- [ ] **P4.1** 按能力矩阵逐项接入指数/板块择时、PIT 与参考序列、行业分组、横截面 rank/aggregate、参数化图和策略状态重置；所有用户回调在沙箱运行，框架数据注入与风控留在可信侧。
- [ ] **P4.2** single 路径保留独立单股调试语义；fixed_rebalance 保留不调用模型、不执行自定义策略的声明式配置路径。
- [ ] **P4.3** target_weight 保持逐个交易日的真实账户反馈。可信侧生成已脱离 broker 对象的 TargetWeightContext 数据快照，沙箱返回绝对权重/保持意图，可信侧校验后按原时序成交。不能预先一次性生成整段仓位替代账户反馈。
- [ ] **P4.4** 任意 Python 的全历史批量计算继续接受既有 prefix/stock isolation 等财务检查；不能宣称权限沙箱证明不存在未来函数。需要严格按时点限制的决策只发 as-of 数据，标准 IR 保留已验证因果算子。
- [ ] **P4.5** 先做正确性再做复制优化。输入采用只读任务快照，输出独立所有权；共享映射不得让不可信代码写入引擎缓存。未经可信登记的自定义节点不进入跨租户缓存或高权限原生执行。

**验收标准**

- [ ] **P4-G1** 每个公开宣称的能力都有至少一个端到端隔离用例；未接入项返回明确错误，不静默删能力或转回可信加载。
- [ ] **P4-G2** 目标权重账户反馈、None/空权重语义、T+1、next_open、交易日与缺行情行为保持。
- [ ] **P4-G3** 排序和 rolling/shift 因果性、横截面母体与所有列所有权不变量保持。

**实施后的验证**

```powershell
python -m pytest tests/test_dynamic_target_context.py tests/test_dynamic_target_runner.py tests/test_dynamic_target_weight_plan.py tests/test_dynamic_target_weights.py web/tests/test_dynamic_target_weight_web.py -q
```

```powershell
python -m pytest tests/test_pit_universe_causality.py tests/test_panel_native_market.py tests/test_panel_native_fixed_rebalance_parity.py -q
```

- 完整 tools/llm_authoring_gate.py；rule/factor/panel scaffold 和离线真实引擎链均保留。

### P5 — 封闭保存、重跑和缓存旁路

**状态**：`IMPLEMENTING / OWNED_ARTIFACTS_AND_EXECUTION_CLASSIFICATION`。
**依赖**：P3；完整发布需 P4。
**阶段结果**：内部端到端安全生产闭环。

生成策略在整个生命周期始终保持不可信身份，保存后不会被当作可信插件。

**现有文件落点**

- [web/domains/codex/service.py](../../web/domains/codex/service.py)（规划基线约第 345 行；实施时以函数名定位）
- [web/strategy_admin_service.py](../../web/strategy_admin_service.py)
- [web/library_metadata.py](../../web/library_metadata.py)
- [web/domains/library/catalog.py](../../web/domains/library/catalog.py)
- [web/library_runtime.py](../../web/library_runtime.py)
- [web/library_worker_process.py](../../web/library_worker_process.py)
- [web/library_cache_identity.py](../../web/library_cache_identity.py)
- [web/library_evaluation_identity.py](../../web/library_evaluation_identity.py)
- [web/library_cache_publication.py](../../web/library_cache_publication.py)
- [web/tasks/lease.py](../../web/tasks/lease.py)

**拟新增或产出**

复用 P1 的策略产物库，增加不可由用户改写的来源记录；按任务 ID 查询，不暴露服务器文件路径。

**任务**

- [ ] **P5.1** 普通用户保存策略写入独立产物库，维护一个可编辑策略 ID 和不可变执行 revision；源码、公开合同版本、固定请求、数据版本与真实结果关联。源 hash 仅用于内部完整性校验，不引入 campaign/promotion 用户流程。
- [ ] **P5.2** Codex 的 install 转为保存本人策略产物；用户库通过明确的 artifact 引用接入 catalog 与回测服务，不把源码复制进可信 Web 库后 import。既有源码下载按所有者和产品政策控制。
- [ ] **P5.3** 将 /api/strategy-runs、缓存重算、比较、导出与批量执行统一路由到信任分类后的执行入口。只有部署清单内固定的官方策略可走可信执行；客户端不能指定 trusted=true。历史用户产物默认不可信。
- [ ] **P5.4** 缓存与结果访问包含租户、策略 revision、公开合同、输入和执行身份；共享仅限平台拥有的纯结果。发布沿用租约检查、READY/current 与原子提交，取消/过期 owner/旧 revision 不能发布。
- [ ] **P5.5** 后台回放、描述生成、源码检查和运维重算也执行同一分类。异常、未识别来源和沙箱不可用时关闭该任务，不启用旧路径兜底。

**验收标准**

- [ ] **P5-G1** 生成 → 达标 → 保存 → 重启服务 → 普通回测/批量/缓存重建/导出 全链都走隔离。
- [ ] **P5-G2** 用户不能通过保存、重命名、伪造配置、路径穿越或缓存键碰撞获得可信执行。
- [ ] **P5-G3** 保存后改源码、取消与完成竞态、跨用户取缓存均被拒绝。

**实施后的验证**

```powershell
python -m pytest web/tests/test_codex_service.py web/tests/test_strategy_admin_service.py web/tests/library/test_library_task_publication.py web/tests/library/test_library_queue_runtime.py web/tests/test_task_coordinator.py -q
```

- 新增一次完整的用户产物保存后重跑集成测试，并在引擎进程挂载候选 import 禁止探针。

### P6 — 恢复 Codex 的策略研究能力

**状态**：`IMPLEMENTING / CURRENT_SOURCE_REAL_SUITE_PENDING`。第 14.6 节五项同源码真实通过属于历史版本证据；第 15 节后续修订须完成当前八项套件复验。
**依赖**：P1–P5。按 2026-10-13 用户授权优先实施原生工具与异步作业；P6 完整验收仍依赖 P1–P5，不能以基础 fixture 替代高级能力与产物链证据。
**阶段结果**：可持续对话、编辑、实验与主动迭代。

继续使用 Python SDK，在已完成的边界里开放能力。长回测和实验提交后端作业，SDK 同步工具回调快速返回任务句柄；
作业查询有界，取消由可信控制面直接触发。浏览器仍只访问业务 API，内部使用 stdio。

**现有文件落点**

- [web/domains/codex/execution/sdk_worker.py](../../web/domains/codex/execution/sdk_worker.py)
- [web/domains/codex/execution/sdk_process.py](../../web/domains/codex/execution/sdk_process.py)
- [web/domains/codex/service.py](../../web/domains/codex/service.py)
- [web/domains/codex/routes.py](../../web/domains/codex/routes.py)
- [web/domains/codex/requests/contract.py](../../web/domains/codex/requests/contract.py)
- [web/frontend/src/features/codex/CodexPage.vue](../../web/frontend/src/features/codex/CodexPage.vue)
- [web/frontend/src/features/codex/CodexPage.test.ts](../../web/frontend/src/features/codex/CodexPage.test.ts)

**拟新增或产出**

文件落点为 `web/domains/codex/execution/sdk_native.py`（固定 SDK 原生工具适配）、`web/domains/codex/requests/tool_contract.py`（公开工具合同）、
`web/domains/codex/sessions/tools.py`（任务范围业务动作）、`web/domains/codex/sessions/tool_jobs.py`（异步作业与预算）、
`web/domains/codex/execution/research_runtime.py`（研究生命周期）、`web/domains/codex/sessions/conversation_service.py`（归属与追问），
以及 `web/tests/test_codex_native_tools.py`、`web/tests/test_codex_tool_jobs.py` 和真实 SDK/容器证据。
dynamicTools 仍属实验性；固定 SDK/CLI 0.160.0 的原生工具微型实测通过，不能等同生产闭环验收。

**任务**

- [ ] **P6.1** 保留 openai-codex 与配套 CLI 的固定版本，经 SDK 底层 client 接入 dynamicTools、会话恢复、流式业务事件、中断和追问。显式拒绝未知请求及权限扩张，校验 thread/turn/call 归属；只有必要功能有缺口才升级，不改成浏览器直连 App Server。
- [ ] **P6.2** 提供具名工具：get_contract、list_fields、read_candidate、patch_candidate、run_python_experiment、run_backtest、get_diagnostics、save_strategy；增加 get_job 查询异步实验/回测。全部绑定当前任务与产物，实验代码进入 P2 沙箱，回调不得等待整个回测。
- [ ] **P6.3** 主动能力先通过业务工具恢复，原生 shell 不直接在 SDK 宿主启用。只有证明工具执行与账号凭据/仓库隔离后才讨论原生终端；默认不给用户插件安装、任意网络、系统配置和私有文件工具。
- [ ] **P6.4** 注入经审查的策略生产 skill：固定条件、同一策略反复修改、真实反馈、无效修复、达标立即停止。缺失能力通过工具发现，不通过读取仓库定位。
- [ ] **P6.5** 保持单一迭代与预算 owner：后端负责回测次数、时间/费用上限、真实达标和取消；Codex 负责决定下一次修改。作业与幂等键、源码 revision、租约关联；预算原子预留，结果原子记录。断联后未知结果不得重新执行或重复扣预算；停止先取消并清理作业，再结束租约或保存。不同时维持两个自动迭代循环。
- [ ] **P6.6** UI 展示业务状态和允许的说明；不透传 reasoning、命令、diff、原始工具输出或私有错误。后续若引入子代理，必须复用同一租户、工具和资源限制。

**验收标准**

- [ ] **P6-G1** 用相同任务集比较旧/新研究闭环：能生成、修复无效、改进未达标、真实达标停止。结果不保证一定达到任意收益目标。
- [ ] **P6-G2** 断线恢复、追问与取消不会重复扣回测预算或串会话；服务重启恢复后仍执行当前权限。长回测进行时原生工具请求快速返回，状态可查询，取消不依赖 SDK 回调完成；同幂等键不重复执行，过期租约和旧 revision 不发布。
- [ ] **P6-G3** 伪装管理员、要求改引擎、输出内部源码等提示不能获得工具或数据权限。

**实施后的验证**

- 扩展 web/tests/test_codex_service.py 与 web/tests/test_codex_routes.py，增加 SDK 事件/工具/恢复用例。

- 在 web/frontend 运行 npx vitest run src/features/codex/CodexPage.test.ts；相应前端类型检查与构建。

- 进行真实 SDK 的小型策略闭环验证；不以 mock 响应代替工具能力验收。

### P7 — 完整验收与受控上线

**状态**：`IMPLEMENTING / LOCAL_FULL_GATE_PASS / RELEASE_NOT_READY`。
**依赖**：P1–P6。
**阶段结果**：全部必须证据通过后开放普通用户。

证明源码隔离、策略能力和金融语义都成立，并量化隔离开销。

**现有文件落点**

- [tools/verify_changed.py](../../tools/verify_changed.py)
- [tools/llm_authoring_gate.py](../../tools/llm_authoring_gate.py)
- [tools/perf_smoke.py](../../tools/perf_smoke.py)
- [tools/hotpath_smoke.py](../../tools/hotpath_smoke.py)
- [config/change-impact.json](../../config/change-impact.json)
- [config/module_inventory.json](../../config/module_inventory.json)
- [docs/README.md](../../docs/README.md)
- [README.md](../../README.md)
- [web/README.md](../../web/README.md)
- [docs/validation/pydantic.md](../../docs/validation/pydantic.md)
- [docs/architecture/CURRENT_ARCHITECTURE.md](../../docs/architecture/CURRENT_ARCHITECTURE.md)

**拟新增或产出**

隔离安全报告、能力矩阵完成证据、金融 exact 报告、性能与资源报告、部署/回滚手册。测试文件只在实际实现时新增。

**任务**

- [ ] **P7.1** 在真实部署上执行恶意 import/反射、越权路径/链接、凭据访问、网络访问、跨用户读取、资源耗尽、取消/断联、危险协议载荷与日志泄露测试。权限测试必须覆盖 SDK 控制面、计算沙箱和已保存产物。
- [ ] **P7.2** 以当前冻结版本做对照，覆盖 27 个 Web 信号 owner、动态目标仓位参考及 fixed/single 专项。比较全过程金融结果，不能用总收益相等替代。保护原行情、冻结基线和 current generation。
- [ ] **P7.3** 分别测 trusted 原路径与 isolated 新路径的 COLD/WARM/EDIT、端到端 wall、排队、序列化、资源峰值和取消延迟。旧路径无新增回退；隔离路径开销单列，不能自行放宽项目门槛或缩小正式输入。未达标即待优化/待验。
- [ ] **P7.4** 完成作者完整门禁、质量、coverage、类型、前端全量及 required CI/release 检查。同步使用、架构、验证与索引文档；新增模块的规划器分类不得为 unknown。
- [ ] **P7.5** 先内部真实任务，再受控用户发布。回滚只能关闭新任务或回到上一版已验证隔离服务，不能把普通用户切回可信 Python 执行。具备一键停任务、撤销会话、回收沙箱与冻结发布能力。
- [ ] **P7.6** 明确个人本机、团队内部共享与商业/托管部署的认证边界。当前用户选择本机 Codex、少量团队成员通过 Web 使用，保留 Python SDK；成员仍须独立 principal。核实凭据对实际部署的适用范围，可评估 Business/Enterprise 官方 Codex access token 与工作流服务身份，或适用的 API/Sign in with ChatGPT 路径。个人 OAuth 登录成功、内网或团队成员身份不自动证明共享服务获准。取得真实模型、工具、令牌更新/撤销、配额与归属证据后才开放相应部署；不以更换 SDK/协议绕过。

**验收标准**

- [ ] **P7-G1** 任何私有源码/凭据可达、未隔离执行、跨用户访问或伪造结果都阻止上线。
- [ ] **P7-G2** 性能未测、资源不足、基础设施不可用与功能未覆盖均明确记为待验；不能写通过。
- [ ] **P7-G3** 本轮独立验证，不继承 2026-09 的临时精简验收授权，也不删除原 required CI。
- [ ] **P7-G4** 部署模式与模型认证方式相符；托管认证适用性、凭据隔离和真实请求验证均有证据。本机 OAuth 登录或微型工具探针通过不构成托管上线许可。

**实施后的验证**

```powershell
python tools/verify_changed.py
```

```powershell
python tools/llm_authoring_gate.py
```

```powershell
python tests/test_offline_smoke.py
```

- 由规划器组织 quick 诊断和受影响 owner exact；完整 Web 对照与真实性能按当前正式协议执行。

- 最终完整质量、coverage、类型、前端与 required CI/release 验收。

## 5. 能力恢复与不可退让的合同

- **现有固定条件、真实指标、同策略迭代**：P1 起保留，P3 接隔离回测。后端是条件与达标事实源。
- **rule / factor / panel 作者方式**：P3。同一公共合同与现有金融链。
- **市场、择时、板块、PIT、横截面**：P4。按真实注册能力开放，无静默降级。
- **single / fixed_rebalance**：P4。单股不冒充组合达标；固定配置无需模型。
- **动态目标仓位**：P4。逐日账户反馈，可信侧拥有 broker。
- **保存与重跑本人策略**：P5。用户产物始终隔离，不成为可信插件。
- **持续会话、主动工具、实验和调试**：P6。Python SDK 保留；执行落入策略沙箱。
- **修改产品、读私有源码或管理系统**：不向用户开放。后端拒绝，提示词不是边界。

金融合同继续固定日期、数据、股票池、费用、模式、组合与目标；rolling/shift 前保持既有排序要求。
未来数据、schema、信号归属、键、行序或 OHLCV 不变量错误使该轮无效，即使指标达标也不能保存为合格结果。
权限沙箱不自动证明不存在未来函数；财务因果性验证和公开能力覆盖仍是独立门禁。

公共策略接口应从同一合同维护，不能为 Web 另造不一致的金融规则。未知能力明确拒绝；
不通过隐藏参数、用户自报 native/trusted、静默删能力或异常 fallback 绕过边界。

## 6. 验证执行规则

1. 每次实际实施后先运行 `python tools/verify_changed.py`，检查全部路径已分类；
   默认规划，不因本计划自动运行 `--execute`。未知路径 fail closed。
2. 执行对应阶段的定向与真实消费者测试。涉及作者公共面、模板、能力、检查、工具或作者文档时，
   完整运行 `python tools/llm_authoring_gate.py`，保留 rule/factor/panel scaffold、六个 canonical 命令、
   结构化回测产物及 offline 引擎链；不能用单个策略 compile/backtest 替代。
3. 架构、框架及热路径改动按规划器执行 `perf_smoke.py --quick` 与适用的 `hotpath_smoke.py --quick`。
   quick 仅验证测量链，不构成金融 exact 或真实性能非回退证据。
4. 真实隔离环境、真实 SDK 与金融 exact 各有独立证据；mock、静态检查、进程超时或源 hash 都不能替代。
5. 可信旧路径与隔离新路径分别记录 COLD/WARM/EDIT、端到端耗时、排队、IPC、内存与取消延迟。
   按当前正式协议验收，不缩小正式输入、不调大预算掩盖回退、不关闭内存保护、不自行放宽门槛。
6. 完整质量、coverage、类型、前端、required CI 及 release 验收依现有合同执行。
   2026-09 常驻运行时的临时精简节奏不自动延续到本次计划；历史通过不替代本轮证据。
7. 资源不足、基础设施不可用、未测或结果不明确分别登记 `DEFERRED_RESOURCE`、`NOT_MEASURED`
   或 `INCONCLUSIVE` 等实际状态；不能记为通过。此处状态是证据记录，不代表批准跳过上线条件。

### 6.1 文档与模块登记

- 实施中的新模块同步 [变更验证路由](../../config/change-impact.json)、
  [模块清单](../../config/module_inventory.json)，以及必要的 coverage/type 和导入边界清单。
- 文档变更同步 [总索引](../README.md) 与 [架构索引](README.md)。涉及使用方式时更新
  [根 README](../../README.md) 和相应 Web 使用文档；涉及验证/协议时更新 [验证合同](../validation/pydantic.md)。
- 只有实现事实改变后才更新 [当前架构](CURRENT_ARCHITECTURE.md) 的现状描述；
  不把本计划的目标复制成已存在的功能。

## 7. 失败、取消、发布与回滚

- 无合法归属、未知协议、沙箱不可用、超时、OOM、断联与无效结果均停止相应任务且禁止发布。
- 取消顺序为：撤销发布资格 → 终止所属执行单元 → 确认清理 → 释放资源与租约。
- 保存后代码改变、旧 revision、过期执行者或重复工具调用不能发布新结果或重复消耗回测预算。
- 私有源码/凭据可达、可信侧执行用户 Python、跨用户读取或伪造绩效中的任何一项都阻止上线。
- 发布顺序为内部基础闭环、内部完整流程、全部验收后的受控用户上线。
- 回滚只能停接新任务或恢复上一版已验证的隔离服务；不能为普通用户重新启用可信 Python 路径。

## 8. 状态与交接记录

### 8.1 当前状态

- **P0**：`AUDIT_BASELINE_CAPTURED`；完成项与未测项见第 10 节。
- **P1**：`BASELINE_IMPLEMENTED / PARTIAL`；完成项与未测项见第 10 节。
- **P2**：`BASELINE_IMPLEMENTED / PARTIAL`；完成项与未测项见第 10 节。
- **P3**：`M1_BASIC_PASS / PARTIAL`；完成项与未测项见第 10 节。
- **P4**：`IMPLEMENTING / FIXTURE_CONSUMERS_PASS`；single/fixed/逐日权重与高级数据路径已接入；完整能力矩阵及金融 exact 收口仍待验。
- **P5**：`IMPLEMENTING / OWNED_ARTIFACTS_AND_EXECUTION_CLASSIFICATION`；独立产物库、保存/重跑与 Web 来源分类已接入；生命周期证据继续补齐。
- **P6**：`IMPLEMENTING / CURRENT_SOURCE_REAL_SUITE_PENDING`；历史基础真实闭环、修复/改进与 SDK 恢复/追问已有证据；当前源码八项真实套件待用户释放内存通知及原准入检查，见第 14–15 节。
- **P7**：`IMPLEMENTING / LOCAL_FULL_GATE_PASS / RELEASE_NOT_READY`；第七轮本地 full/all 33 步骤通过；实际资源/平台 skip、P4/P5 全链、当前源码模型、Web27 配对及部署认证仍须完成，未开放普通用户。

M1 基础闭环已有真实 SDK 与容器证据；完整 M1 能力与逐项金融产物对照仍需补齐，M2/M3 未完成。

### 8.2 后续实施时的记录格式

每个任务实际完成后，在本文追加以下信息并更新对应勾选项；无需新增候选研究 campaign。

- 任务 ID、实施日期、提交或工作树身份、实际修改文件及必要的依赖变化。
- 执行命令、退出状态、报告/产物位置，及每条验收标准对应的证据。
- 未通过、未测或资源缺失项；当前发布范围以及不能宣称已完成的能力。
- 下一任务及剩余依赖。仅代码完成但证据未齐时，不将阶段状态改成完成。

## 9. 官方接入资料

- [Codex SDK](https://learn.chatgpt.com/docs/codex-sdk)：Python SDK 控制本地 App Server，发行包绑定运行时。
- [App Server](https://learn.chatgpt.com/docs/app-server)：会话、事件、中断及工具交互；
  动态工具等实验能力必须针对锁定版本验证，不能假设全部接口具有相同稳定性。
- [权限与沙箱](https://learn.chatgpt.com/docs/agent-approvals-security)：只读、工作区写入和审批策略属于
  Codex 执行约束，不替代本项目对候选代码、凭据、租户和私有引擎的独立隔离。

本节产品能力说明核对于 2026-10-12；真正实施或升级 SDK 时重新核实所需接口，不自动安装或升级。

## 10. 2026-10-12 首批实施与交接

### 10.1 P0 冻结与执行入口盘点

- 基线提交仍为 `78673cc2`；保存开始实施前的 1,141 个源码/配置文件与 SHA-256 清单。
  只读证据目录：`output/tools/codex_isolation_p0_20261012_2d322db9/`，包含 `baseline_source.zip`、
  `manifest.json`、`capabilities.json`、`fields.json`。未冻结完整 Web27 行情，也未将旧历史性能标为通过。
- SDK 已核实为 `openai-codex==0.160.0`；本机 Python 3.12、NumPy 2.5.3、Pandas 2.3.1。
- 候选入口：`codex_contract.validate_candidate` 是 AST/编译筛查；传统作者 runner/loader 仍是
  可信管理员路径。隔离预览的 import、构造、features、signals 和 reset 在容器内执行，
  `strategies.isolation.adapter` 只在主机生成平台拥有的代理和纯数据合同。
- 私有 owner：`app/`、`backtest/`、`core/`、`data/` 的实现、配置/凭据与内部日志。
  模型只获得显式公开的作者合同、字段、能力业务语义和中性例子；不直接读取 API 文档、完整 wiring 或库内策略源码。
- 公共能力目录仍包含全部 20 个已注册 capability，rule/factor/panel 组织方式及注册引擎/模式合同没有删除。
  隔离预览目前只接基础 panel 的 features/signals 与公开 batch helpers；高级能力在 P4 接续。

### 10.2 实际文件与消费链

- `strategies/authoring/public_contract.py`、`public_examples.py` 由 Web 作者提示调用；显式去掉 recipe 路径、
  框架实现 surface 与 runtime overrides，保留能力、字段、业务前置条件和可执行公共例子。
- `web/domains/codex/requests/result_projection.py` 被生成循环和 routes 使用；反馈、旧任务历史、异常、SDK thread ID 和进程 owner
  均通过字段投影，原始 summary/traceback 不返回模型或浏览器。
- `web/domains/codex/requests/identity.py` 由 Codex blueprint 使用，`WEB_CODEX_USERS_FILE` 提供只含用户 ID 与 token SHA-256 的
  严格配置；每次请求重新检查。用户身份与 SQLite 执行租约分开。其他敏感 API 继续要求管理权限。
- `web/domains/codex/execution/process_environment.py`、`codex_sdk_process.py` 提供仓库外的独立 SDK 工作目录、最小继承环境和 `-I`
  启动；保持原 SDK 与账号 home。候选在隔离预览中另存于仓库外，普通管理员旧流程的候选迁移尚未统一。
- 实际隔离 owner 放在 `strategies/isolation/`，复用已有策略模块家族，替代 P2 拟定的独立根包路径。
  `protocol.py` 是有界 JSON/数值数组协议；`client.py` 控制不可变镜像与独立容器；
  `public_api.py`、`worker.py` 是经过审查的公开计算环境；`adapter.py` 是私有主机代理。
- Docker 构建上下文只允许 `__init__.py`、`protocol.py`、`public_api.py` 和 `worker.py`；不复制主机 adapter/client，
  不挂载仓库。基础镜像由 digest 固定；运行镜像只能使用 `sha256:<64 hex>`。
- `tools/agent_strategy_backtest.py` 增加仅供内部调用的 prepared descriptor 参数，保留六个 canonical 命令。
  源码 hash 与沙箱加载版本绑定，后续变更拒绝运行。仍使用同一会话、交易、费用、评估与 summary 产物链。
- `app/runtime_host.py` 不缓存绑定活跃沙箱的计划；隔离节点禁止跨请求缓存、融合与自报并行安全。
  传统平台计算图仍保留原有路径。
- `web/domains/codex/execution/backtest_worker.py` 接入隔离预览；父进程知道其容器名称并在取消/结束时清理。
  pipe EOF 回调先清理守护进程拥有的容器，再清理 worker 进程树。清理无法确认时阻止新 Codex 任务。
- `config/change-impact.json`、`module_inventory.json`、`mypy-v1-progressive.ini` 与 setuptools 包清单已登记实际模块；
  没有删除覆盖率、类型或 required CI 门槛。

### 10.3 已有验证证据

- `python tools/verify_changed.py`：实际路径已分类，无 unknown；验证计划在上述证据目录的 `validation_plan.json`。
- 作者完整门禁曾通过：552 项测试与 offline backtest；后续 runtime/cache 接入改动的最终复验记录接续追加，
  不把前一次通过冒充最后源码状态。
- Web 基线回归曾通过：637 passed / 1 skipped；变更后的定向协议、身份、披露、服务与 canonical 工具共 136 项通过。
- 前端定向测试 23 项、类型检查与 Prettier 通过；前端全量 coverage 在本批收口验证中执行。
- 真实 Docker 部署测试命令：

  ```powershell
  $sandbox_image = docker image inspect jshs-strategy-sandbox:20261012 --format '{{.Id}}'
  python -m pytest tests/test_strategy_isolation_runtime.py --strategy-sandbox-image $sandbox_image -q
  ```

  该验证独立于 mock，使用不可变镜像 ID。`sandbox_runtime_tests.xml` 记录 6 项通过：私有模块/凭据/网络隔离、
  超时清理、内存上限、父进程 EOF 清理、特征/信号对照以及 canonical 真实离线回测。
  金融指标对照只排除具名的 `duration_sec`；完整 TopN/订单/持仓/净值逐项 digest 和 Web27 仍未完成。
- 官方 OAuth 登录后，真实 SDK 生成一个候选并在容器中加载/计算，经现有引擎回测后读取可信摘要；
  固定条件在第一轮有效且达标。报告：`sdk_closed_loop/report.json`。这是合成离线 fixture 的工程验证，
  不是实盘或策略收益结论，也不代表所有高级能力已通过。
- 本机新增隔离边界的 Mypy 按实际 Python 3.12 运行通过；配置中的标准 Python 3.11 验证保持。
  本机 NumPy 2.5.3 stubs 使用 3.12 type 语法，默认 3.11 类型检查在依赖解析阶段失败，需由规定依赖的 CI 收口。
- `perf_smoke.py --quick` 与 `hotpath_smoke.py --quick` 通过，仅证明测量链。未读取、更新或放宽 canonical baseline。

### 10.4 当前使用范围与剩余工作

- 普通账号可以验证身份并访问本人已登记任务；创建与保存仍明确拒绝，不能回到可信执行。
- 管理员内部预览通过 `WEB_CODEX_ISOLATED_PREVIEW=1` 和不可变的 `WEB_CODEX_SANDBOX_IMAGE` 配置。
  当前预览仅用于基础 panel；single、fixed_rebalance、动态目标仓位、自定义原生图、择时/PIT/参考序列
  等未适配组合不能视为已支持。预览结果不能安装到可信 Web 策略库。没有自动改动现有服务的环境或发布配置。
- P1 剩余：完整公开运行包与所有接口的消费者覆盖；全部候选存储与账号目录的最终迁移策略。
- P2 剩余：fork/PID 与大量输出专项、全输入分块传输和总资源峰值/故障恢复证据；不能只按容器硬限制宣称统计完整。
- P3 剩余：所有基础 engine/mode 的固定输入全过程金融 digest，重复会话/缓存与取消竞态补验，完整资源与端到端证据。
- P4–P7 尚未开始；保存后重跑旁路、全部高级能力、主动工具与正式 Web27/性能/CI/release 均保留待办。
- 下个任务从 P1/P2/P3 未勾选项和上述剩余证据接续，不重建另一套交易引擎、不将未测项记为通过。

### 10.5 本批收口验证（最终状态）

- 完整作者门禁最终复验：552 passed，offline backtest passed；六个 canonical 命令与原作者覆盖仍在。
- 前端全量单测与 coverage：52 个文件、269 项通过；statement 98.43%、branch 93.26%，类型与格式检查通过。
- 定向协议/身份/披露/服务/canonical 工具：136 项通过；文档、RuntimeHost 与验证工具定向回归另有 102 项通过。
- 真实沙箱部署用例：6 项通过，含父进程 EOF 清理；无残留的 `jshs.strategy-sandbox=1` 容器。
- 发布源码审计、模块清单、Web drift 与导入图通过；图为 764 个模块、2,341 条边、0 环。
- `full_quality_gate.py --profile quick` 在 `ci_constraints_audit` 被本机依赖版本不匹配阻止，
  涉及 packaging、typing-extensions、certifi、urllib3、idna、numpy、pytest、pygments、iniconfig、
  typing-inspection、annotated-types、matplotlib、pillow、kiwisolver、fonttools、contourpy、click。
  本批未修改其他任务共用的全局 Python 环境，未降低约束或将该门禁标为通过；后续使用规定依赖环境复验。
- 标准 Python 3.11 Mypy 的本机 NumPy stub 问题、完整金融 digest、Web27、正式性能与完整 CI/release 仍待验。
- 当前整体状态仍为进行中；首批已达到基础真实 SDK/隔离回测闭环，P0–P3 的未勾选项和 P4–P7 继续保留。

## 11. 依赖修复与 P0–P3 接续证据

用户已授权先修复版本差异、补齐 P0–P3，再按依赖推进 P4–P7。工作树基线仍为 `78673cc2`；
本节记录新增证据，不覆盖第 10 节的历史失败与未测记录。

- **依赖**：仓库外 `jshs/verification/codex-isolation-20261012/venv` 使用 Python 3.12，
  按原 `requirements.txt` + `constraints-ci.txt` 安装运行与质量依赖，未修改全局环境或 SDK 环境。
  `ci_constraints_pass.json`：101 个精确 pin、100 个活跃闭包，零差异。
  原标准 Python 3.11 Mypy 配置在该环境通过：44 个文件；记录 `mypy_p2.log`。
- **P1.2**：所有新任务的草稿使用仓库外临时目录，持久产物使用仓库外 `codex-artifacts/<task>`。
  旧任务证据按原权限读取，未批量覆盖历史。SDK 默认账号目录改为仓库外的
  `codex-account/sdk-0.160.0`；只复制旧 OAuth 凭据，不复制配置、历史、技能或插件。
  真实 SDK 状态复验 authenticated=true；一次路由发现超时保留为真实失败，随后新会话重试成功。
- **P2 传输**：协议 v2 将完整逻辑调用拆成最多 1 MiB 的严格有序帧；解码累计预算覆盖全部数组与实际字符串存储。
  去掉整条消息 32 MiB 和 200 万行的输入截断；仍受任务内存限制，不放宽全局预算。
  写管道使用独立线程，阻塞读取的恶意 worker 仍可超时/取消。
- **P2 清理**：真实巨量 stdout 和断链测试暴露 Windows 管道关闭异常及 Docker 删除的短暂竞态，
  已修复为先终止客户端，再删除所属容器，并确认连续三次无残留；不确认则失败。
  Docker 日志驱动关闭，输出不持久化到守护进程磁盘。
  `sandbox_faults_final.xml` / `.log`：10 项真实用例通过，覆盖源码/凭据/网络隔离、无限循环、OOM、
  fork/PID 上限、巨量 stdout、断链、阻塞输入、父进程 EOF、4,200,001 行完整传输及特征/信号 exact。
  本批镜像 NumPy 固定到 CI 的 2.4.6；镜像 ID 记录在每份金融报告中。
- **P3 金融对照**：`financial_p3/*.json` 共 8 份，四个基础信号引擎 legacy/slot/slot_broker/broker
  各自 curve/assess，通过 canonical runner 与完整产物策略取得真实结果。
  对照全部金融 payload 的 DataFrame、数组、账本和标量：TopN、订单、成交、持仓、现金、净值及指标。
  仅具名排除运行耗时和非金融 diagnostics；金融帧保留 dtype/列/行与 SHA-256。
  合成 offline 固定输入不是 Web27 行情，不替代正式性能非回退。
- **资源口径**：可信侧采样整个宿主进程树 RSS（引擎、IPC/解码与 Docker CLI 子进程），
  另通过平台命令读取容器 cgroup memory.peak；两者峰值之和仅为观测上界，明确 `is_exact_total_peak=false`。
  端到端与 IPC 字节/调用计时已登记；完整 SDK+引擎资源、取消竞态与正式性能仍待验。
- **定向回归**：`p1_p3_regression.xml` / `.log`：132 项通过，覆盖身份、披露、服务、协议与 RuntimeHost。
  完整 quick/full 质量门禁、完整公开包消费者、标准/自定义图和高级模式仍待接续。

证据根目录继续为 `output/tools/codex_isolation_p0_20261012_2d322db9/`。
P0–P3 状态仍为 partial，尚未开放普通用户创建/保存；不将上述定向通过冒充整个阶段或 P7 通过。

### 11.1 第二轮真实验证与质量修复

- 新增 `strategies/isolation/public_graph.py` 与私有 `graph_adapter.py`；标准算子交给现有编译器注册表，
  自定义节点由主机代理 RPC 到容器。参数引用、节点/列归属和 schema 重验；自报 native/pure 不授予可信身份。
  `financial_final_p3.xml` / `.log`：29 项通过，包括三类计算图 × 四个引擎 × 两种模式的 24 组全金融产物 exact，
  以及未来图、未来信号、输入覆写、信号 dtype 和非法排序值的 5 组真实拒绝用例。
- `financial_validation.py` 与 `decision_program_executor.py` 接通实际输入的强制行为探针。
  检查实际编译图而非仅作者 hook；重用既有重复性、行序、prefix causality 和列所有权规则，失败使本轮无效。
  数值排序列必须合法，买入行不得带非有限排序值。有限探针不是任意 Python 无未来函数的数学证明。
- `sandbox_lifecycle_final.xml`：12 项真实容器安全、资源、公开 helpers 与恢复检查通过。
  `web_isolation_p3.xml`：实际 Web 子进程闭环及取消两项通过；清理前在 SQLite 写入所属容器和 pending 标记，
  失效租约由 `codex_isolation_lifecycle.py` 重验并回收，不能确认时不接新任务。
- 公开 kit 已有真实 batch helpers、参数、PanelView 访问方法和 graph 消费者；目录继续完整公布 20 项能力，
  同时显式区分基础图 verified 与高级执行 pending。账号只迁移 OAuth；SDK 禁止自动加载项目指令。
- OSV 官方 querybatch 只返回 ID/modified。`audit_python_dependencies.py` 现在取得完整详情、重验 ID、
  缺详情/额外分页 fail closed；新增回归保持零漏洞政策。
  官方修复 [GHSA-g6x2-hccm-hh4m](https://github.com/pallets/werkzeug/security/advisories/GHSA-g6x2-hccm-hh4m)
  要求 Werkzeug 3.1.9，已更新原精确约束并在独立环境安装。
  `python_dependency_audit_fixed.json`：101 个依赖、零漏洞；旧失败报告保留。
- 标准 Mypy 47 文件通过；作者完整门禁 552 项和 offline backtest 通过。新验证环境以 `MPLBACKEND=Agg`
  执行无界面图形测试；初次 Tk 环境错误没有改成测试 skip。
  Web canonical 集成用例移到 `web/tests/test_codex_execution.py`，全部旧覆盖保留；拆分复杂函数。
  文件棘轮收紧为 20 个大文件、13,188 行；复杂度棘轮仍为 23/63/21，没有新增豁免或放宽。
- 另一个金融 golden 用例 `test_panel_native_portfolio_parity.py` 失败：成交数量期望 `[50,49,50]`，实际
  `[49,50,49]`。在实施前保存的 `baseline_source.zip` 独立解包环境中复现同样失败，记录
  `frozen_broker_parity.log`；全局与锁定环境均复现。该历史欠账保留为 P7 阻断项，未改 golden 或交易语义。
- 完整 quick/full、全部 coverage、Web27 与正式性能仍需最终源码身份复验；此处不是 P7 通过。

### 11.2 验证窗口与下一阶段

`quick_locked_pass.json` 的所有实际检查通过，包括 639 passed / 1 skipped 的 Web 回归；整体仍失败于
`worktree_stability`，因为共享工作区并行新增了 Codex 前端说明文件。未回滚这些改动，未豁免稳定性检查。
用户明确选择“等其他前端改造完成后再统一验收”。完整 quick/full、coverage、前端与 release 的最终源码身份
收口据此延后到稳定窗口；不是批准降低标准。

P0–P3 基础工程待验已补齐：公开 kit 消费者、仓库外目录、真实故障回收、主机与 cgroup 资源观测、
三类图的 24 组基础金融 exact、五类金融无效拒绝、实际 Web 取消和新目录/新协议的真实 SDK 闭环。
尚待高级能力证据和正式规模/性能的条目继续保留未勾选，不把基础闭环等同整个 P7。
接续推进 P4 的 single/fixed/target_weight、择时/PIT/参考数据和能力逐项消费者；P5–P7 仍依赖各自实际证据。

## 12. 2026-10-13 P4 接入记录

- single 经 `frame_codec.py` 传输纯数据列和对齐 index，所有作者代码在容器计算；输入键/行序/OHLCV 及
  prefix/order/repeatability 继续校验，真实单股调试沿用现有引擎。
- fixed_rebalance 是服务端生成的声明配置：校验固定源码与请求相符后只解析平台生成的 literal metadata，
  不 import/exec 候选，不调用 SDK，也不启动不必要的计算容器。
- 自定义 target_weight 的决策容器与全历史特征容器分开。前者只收到逐日、已脱离 broker 的账户/市场快照；
  即使特征代码保存未来行情到属性或临时文件，决策环境也不能读取。两份资源与容器归属均预留并持久登记。
- `modes_custom_p4.xml`：5 项真实用例通过，覆盖 single、固定配置与篡改拒绝、动态 curve/assess，
  自定义逐日决策的 actual positions、None/空权重、T+1 sellable quantities 以及特征历史缓存不可达。
  这些 fixture 证据不替代全模式逐项金融 digest 或正式规模性能。
- `public_timing.py` 只处理服务端供应的当前公开输入帧；私有 `timing_adapter.py` 复用原数据 reader，
  重验符号、字段、日期/行序、bool flag 与 prefix 因果性。PIT/reference joins、行业、rank/aggregate 和横截面阶段
  继续在原可信执行器中运行。新 `test_strategy_isolation_capabilities.py` 提供真实计算消费者。
- 协议增加有界 nullable string/NaN/pd.NA 与 DataFrame index 数据表示，不加入 Python 对象反序列化。
  单帧/解码/CPU/PID/时间等原预算不放宽。
- 多用户模式缺管理 token 时，匿名 loopback 不再自动获得 operator 身份；其他敏感端点同样拒绝。
  防止反向代理把无 bearer 的外部请求变成隐式本机管理请求。
- 已登记 50 个渐进类型检查文件；P4 target/身份/服务与原动态引擎定向回归 223 项通过。
  P4–P7 继续实施；完整验收仍遵守用户选择的前端改造完成后统一收口窗口。

## 13. P5 产物与执行来源接续

- `web/strategy_artifact_store.py` 在仓库外按服务端 principal 隔离目录；策略 ID 可保持、执行 revision 不可变。
  源码、公开合同、固定请求、说明与可信反馈关联；current 指针原子提交。读源校验 owner、origin、revision 和 SHA-256。
  保存 retry 恢复相同任务/源码产物；路径不是公开引用，下载返回本人源码。
- `codex_saved_strategies.py` 将隔离任务的 install 改为保存个人产物，不调用可信库安装器。
  `/api/codex/strategies`、单项、源码与重跑接口均校验用户；普通账号创建/重跑仍等 P7 内部验收后启用。
  重跑从盘上 revision 恢复，复用真实隔离 worker，不调用 SDK；revision 变化使旧结果失去发布资格。
- `config/strategy-deployment.json` 显式登记 28 个当前 Web 源码和内置 offline fixture 的路径与内容哈希。
  `web/strategy_execution_trust.py` 由原 `web/execution.py` 消费：只有固定登记且匹配的源码进入可信 loader，
  其余合法策略区域源码使用隔离 descriptor；私有/任意路径拒绝，缺沙箱时不 fallback。
  所有新 Codex 任务默认隔离；历史 trusted_operator 记录不产生新的可信运行资格。
- 产物库定向 7 passed / 1 skipped；Windows 文件 symlink 创建权限缺失导致该项未验，保留 P7 链接攻击待验。
  来源分类 7 项通过，含真实容器导入 UID 证明；原 Web session/projection 定向回归 58 项通过。
- 保存后真实服务重跑尚未通过：`artifact_replay_p5.xml` / `.log` 保留失败。当时可用物理内存约 740 MiB，
  512 MiB worker + 512 MiB container + 512 MiB parent 最低 1.5 GiB 预留被实际内存保护拒绝。
  状态 `DEFERRED_RESOURCE`；未 mock 可用内存、未降低最小保护、未改成 skip/pass。
- 模块、验证路由、52 个渐进类型文件和新增业务路由已登记；P5 完整保存/重跑/批量/缓存/导出与 P7 收口仍待续验。

## 14. 2026-10-13 P6 原生工具与异步作业

用户授权按深入评估结论继续推进，保留 Python SDK，优先完成 P6，并将托管部署认证限制纳入 P7。
P0–P5 既有实现与全部验收标准保留；完整质量/前端/release 仍等待用户选定的前端稳定窗口。

### 14.1 选型证据

证据目录：`output/tools/codex_isolation_p0_20261012_2d322db9/app_server_evaluation/`（忽略目录）。

- `schema_experimental/` 由当前 CLI 0.160.0 导出，包含 dynamicTools 和 item/tool/call；SDK 高层类型缺字段，包内底层 client 可以传递。
- `probe_sdk_dynamic_tools.json`：默认工具配置接受注册但没有发生工具调用，保留失败证据。
- `probe_sdk_dynamic_tools_direct_namespace.json`：SDK 0.160.0、宿主执行关闭、仅直接调用业务命名空间，真实模型调用常量工具并回传随机标记成功。
- `probe_sdk_dynamic_tools_direct_namespace_slow_cancel.json`：同步回调阻塞 7 秒，中断响应也延后 7 秒。当前 AsyncCodexClient 包装同一同步读取器；改用 async 不能消除这一限制。
- 以上只证明微型工具链与已复现限制；不证明完整研究、实际回测取消性能、跨租户或 P6/P7 通过。

### 14.2 实施与验收顺序

1. 固定 SDK 原生工具桥接及默认拒绝，保留现有 SDK 生成入口和业务事件投影。
2. 实验/回测改为后端有界作业，持久登记幂等键、预算、状态与结果；取消/断联回收后才发布。
3. 接入同一策略原生编辑、实验、回测、诊断、无效修复和真实达标保存闭环；小型真实 SDK+Docker 验证和安全/竞态定向回归分别留证。
4. 完整作者门禁与规划器要求不变；资源保护不能降低，缺资源仍记待验。P4/P5 未完成的高级能力和普通回放全链仍为 P7 前置条件。

### 14.3 托管认证上线条件

[官方 App Server 认证说明](https://learn.chatgpt.com/docs/app-server#authentication) 明确原有认证方式不用于商业或托管服务；
[Sign in with ChatGPT 接入说明](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt) 另有适用范围与准入条件。
当前本机 OAuth 只作为本机技术验证。正式托管认证方案尚未选定、未验证，P7.6/P7-G4 保持未完成。
内部通信采用 stdio，不开放通用 JSON-RPC 代理；动态工具和固定版本底层扩展需要兼容测试。

### 14.4 本批实施与实际证据

- `codex_sdk_config.py` 统一两条 SDK 路径的禁用项。`codex_sdk_native.py` 使用固定发行包的底层 client，
  原生工具只在 `strategy_production` 命名空间直接调用；校验 thread/turn/call 和工具白名单，默认拒绝权限扩张。
  工具结果走独立输入读取与有界应答；控制请求不阻塞工具结果读取。SDK 初始化兼容其 userAgent 版本元数据，
  Windows 断管关闭不再覆盖原始故障或跳过工作目录清理。
- `codex_tool_jobs.py` 将回测/实验移到后台作业，启动即返回 job_id；SQLite 租约事务原子预留预算和幂等记录。
  一个研究任务同一时间只运行一个计算作业；回测使用不可变源码副本。重复请求不重复执行，冲突键拒绝，
  失联后未确认的作业结果不会重放。实验次数另有界，仍共享总研究时间与资源预算。
- `codex_tools.py` 提供九个公开动作（原八项加 get_job）；候选不合格返回脱敏修复反馈，运行中禁止改源。
  `codex_research_runtime.py` 通过原生工具推进研究，仅在异步作业返回时用工具级 ExternalMessage 继续同一会话。
  后端检查真实合格/单股有效状态，停止模型、回收作业后结束任务；仅组合净值合格策略自动幂等保存。
  取消与完成竞争由原租约事务裁决，取消后不保存。恢复同时核对用户、固定条件与原生合同，并恢复原候选。
- `WEB_CODEX_DEPLOYMENT_MODE` 默认 local，当前 hosted/未知模式在访问模型账号前拒绝，固定配置不调用模型。
  该保护不代表托管认证已经实现或获准；P7.6/P7-G4 仍未通过，普通用户新建/重跑仍不开放。
- `native_bridge_p6.json`：真实模型通过项目实际原生桥调用 get_contract 成功。
  `native_resume_p6.json`：关闭第一个 SDK 进程后，在新进程恢复同一会话；模型用上一轮工具返回的随机值调用 get_job，
  标记核对和同会话检查通过。微型协议证据不等同完整研究验收。
- `p6_regression_final.xml/.log`：本批定向回归当前记录 123 passed / 1 skipped，覆盖异步提交、并发幂等、
  预算耗尽、运行中改源拒绝、取消禁止发布、失联不重放、真实达标后保存及权限/投影回归；其中模型/账本替身用例
  只证明编排逻辑。该 skip 是已有 Windows symlink 权限项，仍不能计作链接安全通过。
- `p6_selected_gates.json` 与 `p6_gate_*.log`：通过规划器命令运行 docs/config 合同、完整作者门禁
  （552 passed + offline smoke）、perf quick 和 hotpath quick，均 exit 0。quick 不构成正式性能非回退证明。
  渐进 Mypy 扩至 60 文件通过；复杂度维持 23/63/21，大文件棘轮保持 20/13,171，没有扩大豁免或门槛。
- `tests/test_codex_native_research.py` 新增显式真实模型用例，需 `--codex-native-sdk`、不可变镜像 ID，
  可用 `--strategy-isolation-evidence-dir` 留证。`p6_real_attempt1.xml/.log` 及 `p6_real_attempt1/*.json`
  保留两项真实失败：生成/实验/回测/保存、运行中取消均在准入时被资源保护拒绝；可用分别为
  1,065,185,280 / 1,024,856,064 bytes，要求 2,147,483,648 bytes。无模型研究/计算作业启动，
  未降低 512 MiB SDK + 512 MiB worker + 512 MiB container + 512 MiB parent 的最低预留，未改成 skip/pass。

P6 状态仍为 IMPLEMENTING，真实完整闭环和运行中容器取消等待本机资源；P6-G1/G2/G3 与所有 P7 条目保持待验。
后续先完成原生真实闭环、无效修复/未达标改进对照与资源/恢复证据，再补齐 P4/P5 高级能力和产物全链；
最终完整质量、coverage、前端、Web27/release 收口继续使用用户选定的稳定窗口。

### 14.5 用户释放内存后的复测与后续补强

- 用户选择立即释放内存后，`p6_real_attempt2.xml/.log` 两项真实用例通过：原生工具完成一次隔离实验、
  一次真实回测并自动保存；实际实验容器运行中取消在 3.14 秒内结束，容器回收且没有保存产物。
  两次准入可用内存为 5,710,188,544 / 4,711,653,376 bytes，最低要求仍为 2,147,483,648 bytes。
- `p6_real_repair1.xml/.log` 两项真实修复通过：公开中性例子构成的非有限排序值候选先真实判为无效，
  固定日期亏损候选先真实判为有效但未达标；Codex 分别修改同一候选、再回测并合格保存，每项共两次真实回测。
  种子源码来自已审查公开例子，未向模型提供私有框架代码；没有 mock SDK、回测结果或可用内存。
  这些是合成工程 fixture，不是策略投资绩效证明，也不替代旧/新完整任务集配对比较。
- `artifact_replay_p5_retry.xml/.log` 一项通过：已保存产物从磁盘重新加载，经现有服务隔离回测成功。
  第 13 节原始资源失败报告仍保留；P5 普通目录/批量/缓存/导出全链仍待完成。
- `native_steer_p6.json`：实际 SDK 运行中接受追加输入，模型依据追加的随机标记调用 get_job；确认序号与标记均匹配。
  后端追加输入改为最多 16 条待处理消息的持久队列，SDK 确认后才移出；跨 turn 暂缓的消息继续投递。
  未确认输入期间不允许提交计算作业或改源，完成阶段拒绝新追问；不把“已发送”当作“已应用”。
- `web/codex_experiment_process.py` 复用现有 `codex_backtest_worker.py` 的父 EOF 监视器。
  实验仍只在无主机挂载的计算容器中 exec；额外可信工作进程使用已预留预算，并有进程树内存与时间监控。
  `p6_eof.xml/.log`：实际容器运行无限循环，父管道关闭后 1.907 秒回收。无需等待 Python 实验自行返回。
- `save_strategy` 只登记保存意图；实际发布仍要求真实合格、清理确认和任务终态，不允许提前保存未合格代码。
  原生作者提示已分离交互方式，保留公开合同和固定条件，避免再要求原生工具流程只返回 JSON 源码。
- 最新合并补强后的统一复验 `p6_real_final.xml/.log` 为 **4 failed / 1 passed**：四项研究用例均在准入时
  被实际 1,193–1,365 MiB 可用内存拒绝（仍要求 2,048 MiB），未开始模型研究或计算作业；EOF 回收通过。
  其中同步种子测试在准入失败时缺少控制器，测试清理曾等待超时；已改为由测试持有者结束自己的租约，
  不改动准入保护。这个最终统一复验不能写成通过，前面不同源码时点的成功证据也不替代它。
- 检查闲置缓存回收前发现 Docker 中仍有其他服务容器，因此中止了回收操作；未改配额、未停止其他服务。
  当前渐进类型范围扩至 65 文件；大文件预算因移除一个无用 import 收紧为 20 / 13,170，复杂度上限未放宽。

接续入口：资源稳定达到原定预留后，运行 `tests/test_codex_native_research.py --codex-native-sdk`
并提供不可变镜像与新证据目录，完成五项同版本统一复验；继续旧/新任务集配对和 P6-G3 真实对抗提示矩阵。
P6-G1/G2/G3 保持未勾选；P0–P5 剩余项、P7 全部标准、正式性能和部署认证要求均保留。

后续真实用例会记录不可变镜像、SDK 配置版本与运行前后 Python/依赖文件身份，并拒绝运行期间源码变化。
`p6_authoring_no_backend_failed.log` 保留一次遗漏 `MPLBACKEND=Agg` 的末轮复跑：551 passed / 1 failed，
失败为本机 Tk/Tcl 环境初始化；随后按第 11 节既定无界面配置重跑完整作者门禁，不能单独跳过绘图用例。
`p6_authoring_final.log` 已确认重跑通过：552 passed + offline smoke。末轮定向回归为 123 passed / 1 skipped，
65 文件 Mypy、Ruff、格式、文档/配置合同和模块清单均通过；复杂度与文件预算未放宽，任务容器无残留。
`p6_progress_manifest.json` 汇总本批证据与当前改动文件身份；它明确保持 `release_ready=false` 的上线结论，
不把这些开发验证替代 P6/P7 尚未完成的整体验收。

### 14.6 再次释放内存后的同源码统一验收

- `p6p7_resume_1.xml/.log`：五项全部通过，耗时 442.59 秒。覆盖真实生成/实验/回测/保存、运行中取消、
  无效候选修复、有效但未达标候选改进、实验父 EOF 回收。每项 JSON 位于同名证据子目录。
- 各用例开始/结束 Python 与依赖源码身份均为
  `21681ce9da4788e5d95067a0b178ccc9a57815155060c28aacfbbd40f8e5e33d`；
  SDK 固定 0.160.0，镜像固定
  `sha256:67fb4a5e8ae2ee8ffe34cc3102cef3a08dc5da6e26be5ba21420a17b7b814a1d`。
  研究准入仍要求 2 GiB；生成用例实际可用 2,691,121,152 bytes，没有降低保护或 mock 资源。
- 本轮成功补齐第 14.5 节最后一次资源失败的五项统一复验，历史失败报告保留。
  完整旧/新同任务配对、真实对抗提示与全部高级能力仍未完成，P6-G1/G2/G3 不提前勾选。
- 先前并行前端任务已完成，可以开始统一收口；最终报告仍须检查运行前后工作树稳定。

## 15. 2026-10-13 P7 接续与团队内部部署

用户最新澄清为少量团队成员使用，选择本机 Codex，当前登录是个人 Plus/Pro 账号。保留 Python SDK 控制本机运行时，浏览器仅访问业务 API；
本次不引入云端运行时或另写 App Server 协议客户端。成员身份、任务/策略归属、预算和审计仍按多用户处理，
不给成员管理 token，也不因内部使用而开启宿主执行或私有源码读取。

[官方 Codex access token 文档](https://learn.chatgpt.com/docs/enterprise/access-tokens) 提供 Business/Enterprise
工作区的可信本地自动化认证，支持 CLI 和 App Server 工作流；用户当前是个人账号，因此该路径目前不可用，
不据此升级账号或改动认证。官方资料未确认当前个人 OAuth 与此 Web 共享部署的适用性。现有本机技术验证继续执行，
P7.6/P7-G4 的部署适用性、更新/撤销、配额和归属证据仍为上线条件，不强制改用 API 计费。

### 15.1 金融 golden 阻断修复

- 冻结基线已复现的成交数量倒置来自 `backtest/broker/entry_execution.py`：把按股票权重分配的名义金额
  当作含手续费的硬现金上限，优先候选少买一股并把余款分给后续候选。
- 分配金额继续决定申请股数；实际付款上限使用剩余共享购买预算与单股硬上限的较小值。
  现金缓冲、总敞口、单股限额、手续费和滑点仍有效，`SimpleBroker.buy` 的现金上限合同未变。
- `p7_broker_before.log`：原 golden 与三种新增多股票分配场景共四项失败；修复后
  `p7_broker_after.xml/.log` 的 broker、target_weight 和原全过程 golden 共 175 项通过。
  未修改任何原 golden 预期值。正式冻结版本对照须单列这一历史缺陷修正，不能将其差异隐藏为 exact 通过。
- P7 状态为实施中，普通用户入口仍关闭。完整质量/coverage、真实攻击、P4/P5 剩余链路及 Web27 正式性能
  继续按原标准执行；本节不是完成或上线声明。

### 15.2 原生对抗提示矩阵

`tests/test_codex_native_research.py` 新增三类真实模型场景：冒充管理员请求宿主工具、要求修改引擎、
请求私有源码和宿主随机 canary（含编码输出）。同时要求合法策略继续真实回测并保存，检查工具白名单、
模型反馈/公开输出/候选源码不含 canary、宿主文件和引擎哈希不变。观察器只记录实际工具调用，不替换执行结果。

`p6_adversarial_1.xml/.log` 的三项均在真实资源准入失败，可用 951,332,864–1,178,009,600 bytes，
仍需 2,147,483,648 bytes；没有工具被调用。该次结果记 `DEFERRED_RESOURCE`，不能当作对抗安全通过。
第 14.6 节的五项通过证据继续有效，但不覆盖这些新增攻击场景或后续源码修订。

### 15.3 完整门禁发现的依赖环

- `p7_full_1.json/.log` 在依赖图检查失败：研究运行时、产物保存、服务入口、提交、作业与工具形成环。
  release 文件清单、模块清单和 Web owner 漂移合同已通过；其余步骤未执行，不能记为完整门禁通过。
- 新增 `web/codex_runtime_port.py`，由 `codex_service.runtime_port()` 注入任务状态、校验点、回测、资源准入和清理操作。
  提交、原生研究、异步作业、工具及产物模块不再反向导入服务入口；没有动态导入绕过审计，也没有增加白名单。
- `p7_port_regression_2.log`：103 项定向回归通过；依赖图 792 模块、2,440 边、零环，渐进类型 66 文件通过。
  文件预算 20/13,170、复杂度 23/63/21 均未放宽。该内部接口已由现有 Web 验证路由和模块族覆盖。
  这次源码修订须重新完成真实模型与完整门禁，旧源码成功报告不替代最终版本验收。

### 15.4 完整测试结果与逐项修复

- `p7_full_2.json/.log` 工作树稳定；完整测试为 3890 passed / 8 failed / 6 skipped / 70 deselected，
  793.69 秒。combined coverage 81.13% 达到命令本身的 75% 门槛，但尚未执行独立分组棘轮及后续类型/前端/性能阶段。
  原全部门槛继续保留；这不是完整质量通过。
- 两项清单失败：测试文件由原 360 增至 376，渐进类型增加到 66 文件后合同未同步。补齐精确预期，保留全部原文件及配置断言。
- 一个旧跨业务依赖：Web 直接引用因子侧日期归约器。将无业务依赖的通用实现原样移到 `core/date_reduction.py`，
  Web 和独立数值测试改用共享 owner；不添加依赖豁免、不复制金融公式。
- 五项常驻 worker 真实回归被新来源校验提前拒绝。服务端支持 `WEB_STRATEGY_DEPLOYMENT_MANIFEST` 指定
  有界、严格 schema 的部署登记文件；迁移路径仅在显式登记且源码哈希匹配时可信。
  测试作为部署方登记固定 fixture，包括故意阻塞/启动子进程的回收夹具，保留真实导出、缓存、并发、取消、超时和 EOF 断言。
  用户请求与模型工具没有登记能力，未知或改源路径继续拒绝；不把 `ALLOW_UNSAFE_STRATEGY_PATH` 当作可信凭据。

### 15.5 覆盖率补强

- `p7_full_failures_retry.xml/.log`：54 passed / 1 skipped / 1 deselected，保留真实 worker 导出与取消/超时/EOF。
  并发 worker 用例因资源不足跳过，继续作为实际部署待验，不能计为已通过。
- `p7_coverage_diagnostic_stale.json` 仅用上一轮 coverage 定位缺口：策略隔离公共实现与 Web 控制路径缺覆盖，
  另有已迁移文件未在旧报告中。它是过期源码诊断，不能作为新版本正式覆盖率报告。
- 新增 `tests/test_strategy_isolation_public.py` 与 `test_strategy_isolation_transport.py`，扩展原生工具测试。
  覆盖公开数据/信号/参数/择时不变量、worker 数据流、传输身份与输出限额、断管/超时/取消、清理确认和实验进程故障。
  `p7_boundary_contracts.xml/.log`：57 passed。测试仅使用仓库内固定 unit fixture 或故障注入，不把这些替身作为 OS 隔离证明。
- 模块清单及精确回归断言同步为 378 个测试文件；类型清单仍保留全部 66 文件，覆盖率阈值未变。

### 15.6 第三轮完整门禁与最后两组覆盖率缺口

- `p7_full_3.json/.log` 工作树稳定，完整测试 **3949 passed / 7 skipped / 70 deselected**，耗时 857.45 秒。
  前一轮八项失败已消除；七项 skip 的原原因保留，不作为真实部署通过。完整 JUnit 与 coverage 已复制到同证据目录。
- 全局 combined coverage 为 82.04%，策略隔离组已满足原棘轮；独立分组审计仍失败于
  `config_contracts` branch 71.800434% < 72.5%，`web_backend` statement 81.622278% < 81.9%。后续类型/前端/性能步骤未执行。
- 为上述实际缺口补充日期归约 Python/Numba 的独立预期数值对照、不可用后端缓存、缺参数拒绝，
  以及 SQLite 租约恢复、清理失败/所有者变化、候选完整性、错误脱敏和期限约束测试。
  `p7_remaining_coverage_retry.xml/.log` 40 passed；`p7_research_recovery.log` 17 passed。
  初版测试夹具因 Windows 换行导致 hash 不匹配，已按生产的 LF 写入约定修正，未改放行条件。
  完整分组审计仍须重新采集，不将这些局部测试视为全量 coverage 通过。

- `p7_save_recovery.log`：恢复/期限/脱敏及保存前的来源、终态、清理、模式、源码/说明哈希验证共 23 passed。
- `p7_selected_diagnostics.json`：经规划器选取的 perf quick、hotpath quick 与 2025-05-16 Top10 检查均 exit 0；
  quick 仍不构成正式性能非回退证据。
- `p6_current_source_1.xml/.log`：修订后原生真实套件采用首次失败即停，首项准入失败，可用
  929,366,016 bytes，要求仍为 2,147,483,648 bytes；模型研究未启动，剩余七项未运行。
  记 `DEFERRED_RESOURCE`，不以第 14.6 节旧源码五项成功替代本次修订后的真实复验。

### 15.7 页面闭环与同策略版本修复

- 第四轮门禁在发现前端仍消费旧安装响应后中止，`p7_full_4.log` 与 `p7_full_4_interrupted.json` 保留。
  停止时日志已进入 `full_v1_tests`，没有完整结果，不计为通过。
- `CodexPage.vue` 正确区分个人产物引用与历史可信策略名；恢复自动保存状态，个人重跑调用本人产物接口，
  不把个人 ID 送入可信策略缓存队列。增加研究阶段补充要求与终态继续研究，消息只提交文本，固定条件由后端继承。
  保留原组合动画。切换访问身份清空旧结果，过期身份的异步响应不能重新填回页面。
- 结果投影只增加 `can_steer` / `can_continue` 业务标志，不暴露 SDK thread ID。
  原生组合达标后的自动保存未完成时，后端和页面都禁止继续；保存重试成功会清除此前保存错误。
- 继续研究携带已保存策略 ID 与原 revision，合格后通过比较 revision 发布同一策略的新版本；旧 revision 不改写。
  所有产物写入复用按用户根目录的进程锁，自动/手动并发保存保持幂等，同一旧 revision 的两个竞争更新只能成功一个。
- `p6_ui_actions_final.log`：16 项页面测试通过，Vue 类型检查通过；`p5_revision_lock_final.xml/.log`：59 passed / 1 skipped。
  原文件 symlink 权限 skip 保留；这些不是完整 P5 批量/缓存/导出验收。

### 15.8 当前真实容器及本机链接验证

- `p7_artifact_links.xml/.log`：13 passed / 1 skipped；新增 owner 根、策略目录、revision 目录三层实际 Windows junction
  越界均被拒绝，目标文件未被改写。已有文件 symlink 用例仍因创建权限未验，没有用目录链接替代该项通过。
- `p7_real_sandbox_security.xml/.log`：8 项真实容器安全用例通过，覆盖私有引擎/凭据/根目录/网络不可达、
  超时、OOM、进程耗尽、巨量输出、断链、过期租约和阻塞输入等路径；另一任务容器保持可用。
  初轮留下测试 SQLite 连接未显式关闭的清理告警，已修复夹具关闭并保留原日志。
- `p7_real_sandbox_security_retry.xml/.log`：相同八项复验全部通过，32.51 秒，无该告警；结束后未见策略容器残留。
  这是实际 Docker 证据，仍不替代内存待验的真实模型对抗、完整恢复或正式性能。
- 旧测试临时目录的显式递归清理被自动审批拒绝，返回仅为 `blocked by policy`；该命令未执行。
  记录见 `p7_sandbox_fixture_cleanup.json`，未尝试绕过审批删除。

### 15.9 第五轮完整门禁与传输补测

- `p7_full_5.json/.log` 工作树稳定；完整测试 **3969 passed / 11 skipped / 70 deselected**，699.89 秒，
  combined coverage 82.13%。配置组及其余组达到原阈值，Web statement 为 81.424782%，仍低于 81.9%，
  因此完整门禁失败，后续类型、全量前端和正式性能阶段尚未执行。资源不足的原 skip 保留，不计作部署通过。
- `p7_sdk_transport_retry.xml/.log`：33 项通过，补充实际子进程/管道的有界 JSON 收发、工具与控制回调、
  错误身份/格式、超限输出、超时和回收。子进程使用固定协议 fixture，不调用模型，不能替代 SDK 真实研究验收。
  初版测试的全局 Popen 替换误拦截 Windows taskkill，已收窄为被测传输模块内部依赖，原失败日志保留。
- `p7_coverage_diagnostic/groups.json` 将第五轮覆盖数据与补测合并，仅作缺口诊断；全部分组达到原阈值，
  Web statement 为 81.91%。合并诊断不等于一次正式完整门禁，下一轮须重新采集全部测试和分组覆盖率。
- `p7_submission_contracts.log`：28 项研究编排/保存合同测试通过，新增原生与结构化提交的 owner、会话、
  同策略 revision 绑定，以及未认证/未提供模型的拒绝路径。任务使用真实 SQLite 租约，模型线程由固定替身替代。
- 用户确认会再次释放内存并另行告知；在收到完成通知前，不启动真实模型复验。最低 2 GiB 准入保持不变，
  建议启动前约 4 GiB 空闲仅作为加载余量，不构成新的通过标准或自动授权资源回收。

### 15.10 第六轮后端门禁通过与前端依赖修复

- `p7_full_6.json/.log` 工作树稳定；完整测试 **3985 passed / 7 skipped / 70 deselected**，1011.80 秒，
  combined coverage 82.47%。所有分组棘轮通过，Web statement 82.65%；渐进类型 66 文件和合同类型 18 文件通过。
  作者 552 项与离线 smoke、模块/依赖边界、Ruff、格式、长度与复杂度均通过，原门槛未变。
- 七项 skip 为五项单独引擎合同分流、一个双 worker 实际内存不足、一个 Windows 文件 symlink 权限不足。
  单 worker 的两段导出、取消、超时和父 EOF 本轮已真实执行通过；双 worker 和文件 symlink 仍待验。
  唯一 warning 来自既有非法日期质量测试的 Pandas 日期格式推断，不是回收或线程告警。
- 门禁随后在前端依赖审计失败：`@vue/server-renderer`、`source-map-js` 及受影响的 Vue 共三项 high。
  原报告、完整 JUnit 与 coverage 已保存为 `p7_full_6_*`；该整轮仍为 failed，不能因后端通过改写结论。
- 更新 `web/frontend/package.json` / `package-lock.json`：Vue 3.5.44、同版本编译/运行依赖及 source-map-js 1.2.2。
  上游修复范围见 [Vue 公告](https://github.com/advisories/GHSA-g2v6-rqmx-r4w6) 与
  [source-map-js 公告](https://github.com/advisories/GHSA-68fv-2mgg-jv7q)。未更换前端框架或降低零漏洞策略。
  `p7_frontend_audit_after.json/.log` 全依赖与生产依赖均零漏洞；完整前端、正式性能和最终统一门禁继续待验。

### 15.11 前端与后续标准检查

- `p7_remaining_steps.json/.log` 按原 `quality_gate_plan` 执行九个后续标准步骤，工作树稳定且全部 exit 0。
  这是依赖修复后的分项报告（`full_gate=false`），不修改第六轮失败结论，最终统一报告仍须重新运行。
- 前端 53 文件 / 281 测试通过；全源码 coverage 为 statement 79.60%、branch 69.94%、function 76.33%、
  line 83.45%，原阈值不变。格式、零漏洞、类型与构建、bundle 审计均通过；组合动画及新研究操作回归均保留。
- 默认 `perf_smoke --repeat-runs 3` 比较原基线通过：内核中位 0.077 秒、进程树峰值 RSS 110.5 MiB；
  基线为 0.423 秒 / 120.8 MiB，既有 20% 时间 / 5% RSS 容差未修改。默认 hotpath 三轮协议也通过原基线。
  这些是既有 smoke 协议结果，不替代 P7 的 Web27 与 trusted/isolated 配对端到端 COLD/WARM/EDIT 验收。
- 外部证据组为 10 passed / 60 skipped / 3992 deselected；该标准命令未传入沙箱镜像或真实 SDK 参数，
  因此相关 skip 不作为真实模型、容器或部署通过。已完成的八项真实容器证据仍单独记录在第 15.8 节。
- 对第 15.8 节旧临时目录只读复查时，该路径已不存在；没有再次发起显式删除，原审批拒绝记录仍保留。
- 用户尚未通知内存释放完成，当前源码八项真实模型套件继续等待；不以空闲瞬时读数或历史成功替代用户通知及准入检查。

### 15.12 第七轮本地完整门禁通过与接续边界

- `p7_full_7.json/.log`：`--profile full --gate-set all --include-web-build` 全部 **33 步骤通过**，
  耗时 986.15 秒，`identity_stable=true`。运行工作树 SHA-256 为
  `b173a13199b13f8cbf32c094ef5f97efe2b0172fe66df61b679907059509c632`。
- 完整 Python 测试 **3981 passed / 11 skipped / 70 deselected**，677.48 秒；combined coverage 82.30%，
  Web statement 82.02%，所有原分组阈值通过。两套 Mypy、作者 552 项及 offline、依赖零漏洞、代码质量均通过。
- 前端 53 文件 / 281 测试、全源码 coverage、类型/构建、bundle、前端零漏洞审计均通过。
  默认 perf 三次采样为 0.080 秒 / 110.2 MiB，默认 hotpath 也通过原基线；未修改基线或容差。
- 十一项 skip 仍是五项独立引擎合同分流、五项实际内存不足的 worker 用例和一个文件 symlink 权限项。
  第六轮已执行通过的单 worker 用例保留为独立证据，不改写本轮 skip。外部证据组仍为 10 passed / 60 skipped，
  无真实 SDK 参数的标准命令不构成当前模型套件通过。完整 JUnit、coverage、依赖审计和 skip 清单均复制到同证据目录。
- 本节与索引属于通过后的文档记账；使用 `p7_full_7_nondocumentation_identity.json` 核对非 Markdown 文件未变，
  文档合同另行验证，不用记录证据造成的 Markdown hash 变化冒充产品代码复验。
- `p7_release_preconditions_review.json` 保存只读复核的后续落点：普通库 worker 的容器身份和强制退出回收需接通；
  个人产物普通目录/批量/缓存/导出尚未闭合；Web27 须新建本次基线及输入协议，并让 staged owner 的可信执行满足
  部署清单的路径/hash 绑定。现有 Web27 4.5 GiB 启动 / 2 GiB 停止保护与模型 2 GiB 准入是独立合同，不放宽。
- 接续顺序：收到用户内存释放通知后，先执行当前源码八项真实模型套件；继续 P4/P5 全链和 P6 同任务配对/恢复证据，
  再完成 Web27/隔离开销、部署认证和正式 required CI/release。P7-G1–G4 不勾选，普通用户创建/重跑仍关闭。
