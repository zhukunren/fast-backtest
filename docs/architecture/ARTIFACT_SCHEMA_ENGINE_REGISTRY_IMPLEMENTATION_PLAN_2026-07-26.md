# Artifact Schema 与 Engine Registry 实施方案

Status: approved active plan
Decision date: 2026-07-26
Scope: 主项目 V1

本方案落实两个已批准的架构决定：近期优先消除 artifact catalog key 的路径推断，随后把五个
内置 engine 的静态工厂收敛为受控注册表。外部自定义 engine、目录扫描、entry point 自动发现和
文本 DSL 不在本方案范围内。

本文描述尚未完成的工作，不覆盖 `docs/architecture/CURRENT_ARCHITECTURE.md` 中的当前事实。
每个工作包完成后必须先回写当前架构和验证证据，再进入下一阶段。全部完成后按架构文档维护规则
从活动文档树删除本计划，由 Git 历史保存实施过程。

## 1. 决策摘要

| 主题 | 决策 | 原因 |
| --- | --- | --- |
| Artifact 语义 | writer 显式提供 `catalog_key` | 路径只表示位置，不再决定语义 |
| Artifact schema | 使用 Python frozen dataclass 和不可变 registry | 复用类型检查，不新增解析器和 DSL 版本 |
| 现有 catalog key | 保持名称和 manifest 字段兼容 | 避免无收益的协议与 reader 迁移 |
| generation 协议 | 首轮保持 `v1-schema-v2` 和当前 manifest 结构 | 只有持久格式变化时才允许升级 release/protocol |
| Engine composition | 建立五个内置 engine 的不可变 registry | 消除 ID、factory 和 capability 的分散事实源 |
| 外部 engine | deferred，继续禁止 | 当前没有真实消费者，且会扩大代码执行与兼容边界 |
| V2/V3 | 保持独立，不注册到 V1 | 遵守产品边界和隔离治理 |

实施顺序固定为：

```text
Artifact 合同冻结
-> 显式 ArtifactSpec / ArtifactSource
-> 移除生产路径推断
-> generation 兼容与完整门禁
-> 内置 Engine Registry
-> capability 收敛
-> 外部扩展重开评审（不属于本方案交付）
```

## 2. 当前基线

### 2.1 Artifact

- `backtest/artifacts/catalog.py` 维护不可变 `ARTIFACT_CATALOG`，登记 owner、schema version、
  writer、reader 和 generation rule。
- `ArtifactSource` 已包含 `path/relative_path/catalog_key/required`，可以直接作为显式 emission
  合同，不再新增同义 dataclass。
- `backtest.reporting.write_run_result_outputs()` 目前只返回 `Path`；
  `sources_from_output_paths()` 随后用目录、文件名和后缀调用 `infer_catalog_key()` 恢复已丢失的语义。
- `web/cache_generation.py` 已显式声明 filename、catalog key、artifact type 和 required，可作为
  迁移参考。
- staging/publish 已校验相对路径、catalog、owner、schema、size 和 SHA-256，并以 READY/current
  原子发布；本方案不重写该协议。

### 2.2 Engine

- `core.portfolio_engine.PORTFOLIO_ENGINE_IDS` 固定五个 ID。
- `backtest.engines.catalog.compose_engine()` 以静态分支惰性创建 preset。
- `PortfolioEngine`、`EngineRequest` 和 `EngineResult` 已形成明确合同。
- mode、策略加载、decision 构建、配置校验和 execution artifact 投影仍包含 engine-specific 分支，
  尤其是 `fixed_rebalance`。
- `ExecutionArtifacts` 仍是三个已知类型的封闭 union；本方案不开放任意结果类型。

这些基线当前可用且已通过门禁。实施目的属于显式化和可维护性改进，不得把迁移描述为修复已发生的
持久数据损坏，也不得以架构名义放宽现有正确性、性能或发布标准。

## 3. 目标与非目标

### 3.1 目标

- artifact 的 semantic key 在写入点产生，并在 staging 时验证。
- 路径规则只验证 key 是否允许写到该位置，禁止由路径反向猜测 key。
- 保持现有输出路径、catalog key、manifest 字段、generation reader 和 rollback 能力。
- 所有动态多文件产物具有显式、确定性的 path rule 和 cardinality。
- 五个内置 engine 的 ID、factory 和通用 capability 由一个不可变 registry 拥有。
- 配置校验、composition 和 CLI/验证工具读取同一份只读 engine catalog view。
- 保持默认 `legacy + curve` 惰性导入和运行时模块预算。

### 3.2 非目标

- 不创建 YAML、JSON 或自定义文本 Artifact DSL。
- 不允许按目录、文件名、模块路径或 `module:Class` 自动加载 engine。
- 不提供可由普通配置或 Web 请求调用的 `register_engine()`。
- 不发现或执行第三方 entry points。
- 不把 V2/V3 接回 V1 CLI、Web、配置或策略 loader。
- 不扩展 `ExecutionArtifacts` union，不引入通用任意 artifact writer。
- 不因内部实现变化自动提升 schema version、generation protocol 或 release ID。
- 不保留长期双写、双 manifest 或永久 feature flag。

## 4. Artifact 目标合同

### 4.1 ArtifactSpec

将现有 `ArtifactCatalogEntry` 演进为 frozen `ArtifactSpec`。第一阶段最小字段如下：

| 字段 | 约束 |
| --- | --- |
| `catalog_key` | 稳定唯一键；首轮沿用当前名称 |
| `owner` | 领域 owner，不得为空 |
| `schema_version` | 对应持久内容合同，必须为正整数 |
| `writer` / `reader` | 稳定组件标识，不用于动态 import |
| `generation_rule` | 仅允许当前受控枚举 |
| `media_type` | 受控格式，例如 CSV、JSON、JSONL |
| `path_rule` | exact 或受限 template，只做正向验证 |
| `cardinality` | `one`、`optional_one` 或 `many` |

`required` 保留在 `ArtifactSource`，因为同一种 schema 在不同 run 状态下可能是可选产物。
内容 validator 只在已有稳定 JSON/表格合同时显式绑定；首轮不构建通用表达式校验语言。

### 4.2 ArtifactSource

继续使用现有合同：

```python
ArtifactSource(
    path=physical_path,
    relative_path="net_value_unique_date/portfolio_fills.csv",
    catalog_key="execution_ledger",
    required=True,
)
```

writer 必须在创建 `ArtifactSource` 时知道 key。staging 执行以下 fail-closed 校验：

1. key 已注册；
2. relative path 安全且匹配该 spec 的 path rule；
3. 同一路径不重复，同一 spec 不违反 cardinality；
4. 文件存在，owner/schema 与 registry 一致；
5. size/hash 与最终 manifest 一致。

所有集合输出继续按 `relative_path.casefold()` 确定性排序。

### 4.3 兼容原则

- `catalog_key` 继续作为 manifest 的稳定语义字段，不增加同义 `schema_id`。
- 第一轮不改变 manifest shape，不改变 `GENERATION_PROTOCOL_VERSION` 和 `RELEASE_ID`。
- 旧 READY generation 必须可由新 reader 读取、校验和回切。
- `infer_catalog_key()` 和 `sources_from_output_paths()` 在迁移窗口内可作为兼容 adapter 保留，
  但生产主链最终必须为零调用。
- 兼容 facade 只能从显式 `ArtifactSource` 投影 `Path`，不得再次独立写盘或推断 key。
- 若实施中发现必须改变持久 manifest，立即停止当前工作包，另立协议升级方案；禁止静默修改
  `v1-schema-v2` 语义。

## 5. Engine Registry 目标合同

### 5.1 内置注册记录

Artifact 工作流完成后，再引入 frozen `EngineRegistration`：

```python
EngineRegistration(
    engine_id="broker",
    api_version=1,
    factory=compose_broker_preset,
    supported_modes=frozenset({"curve", "assess"}),
    decision_kind="signal",
    execution_kinds=frozenset({"ledger"}),
    requires_strategy=True,
)
```

factory 必须保持惰性导入。registry 在定义后不可变，不提供运行期注册 API；重复 ID、非法规范化、
factory 返回错误 ID 和 capability 不一致必须在聚焦测试或启动预检中失败。

### 5.2 分层所有权

- `backtest/engines/registry.py` 拥有注册记录和 factory，不允许 `core/` 反向 import `backtest/`。
- application/configuration 组合层向配置校验传递只读 catalog view；不得复制第二份 ID 白名单。
- `compose_engine()` 保留稳定入口，内部改为 registry lookup，避免调用方迁移扩散。
- 通用 supported mode、requires strategy 和 decision kind 可从 registration 读取。
- `fixed_rebalance` 的目标权重解析、行情装载和 decision 构建仍是显式领域逻辑；在没有第二种同类
  engine 前，不抽象成任意 callback 管线。
- reporting 继续按现有 `ExecutionArtifacts` 类型投影，不允许 engine 自带任意 writer。

### 5.3 确定性与安全

- registry 内容由代码内固定声明产生，不扫描 filesystem、环境变量或安装包。
- 展示和错误信息使用稳定顺序；无业务顺序时按 ID `casefold()` 排序。
- registry import 不加载 broker、fixed rebalance 等可选重模块。
- registry import 不写 stdout/stderr、不修改进程环境、不注册退出钩子。
- engine ID 和 factory identity 写入现有 run provenance 的变更必须单独评审，不在本阶段擅自改变
  持久 schema。

## 6. 工作包

### A0：合同冻结与库存

交付：

- 列出所有生产 `infer_catalog_key()` / `sources_from_output_paths()` 调用点。
- 为 run-result-only、session-complete 和 Web cache 固定规范化 manifest golden。
- 固定每个当前 catalog key 的合法 path pattern、cardinality、writer 和 reader。
- 覆盖动态 trading/processed frame、single-stock、run metadata、log/events 和 Web cache。

退出条件：库存无未分类生产 writer，golden 能区分 manifest 语义变化与时间戳/hash 数据变化。

### A1：类型化 ArtifactSpec

交付：

- 在 `backtest/artifacts/catalog.py` 增加 frozen spec 和 registry 自校验。
- 保持 `ARTIFACT_CATALOG`、`catalog_entry()` 和现有 key 的兼容读取面。
- 为 exact/template path rule、cardinality、重复 key 和非法 spec 增加单测。
- staging 增加 key 到 path 的正向验证，不改变 manifest 输出。

退出条件：现有 generation 测试全部通过，规范化 manifest 与 A0 golden 等价。

### A2：writer 显式 emission

按以下顺序迁移：

1. `backtest/reporting/stage_outputs.py`；
2. `backtest/reporting/artifact_outputs.py`；
3. `backtest/artifacts/runtime.py`；
4. `app/session_metadata.py` 和 run protocol extra paths；
5. Web cache 与 rollback 工具做合同对齐，不重写已显式的实现。

每个 writer 写盘后返回 `ArtifactSource`。仍需要裸路径的调用方通过同一结果投影 `.path`，禁止
第二次执行 writer。异常、中断、无信号和 `FAST_PIPELINE=1` 路径必须保持当前行为。

退出条件：run-result 和 session generation 不再依赖路径推断；Web cache 行为与 manifest 不变。

### A3：关闭生产推断

交付：

- 生产主链移除 `sources_from_output_paths()` 调用。
- 增加静态合同测试，禁止 `app/`、`backtest/reporting/`、`backtest/artifacts/runtime.py` 和 `web/`
  新增路径推断调用。
- 未登记 key、key/path 不匹配、错误 cardinality 和未知动态名称全部 fail closed。
- `infer_catalog_key()` 仅留兼容测试/过渡调用；是否删除公开导出由单独兼容审计决定。

退出条件：生产调用库存为零，旧 generation reader/rollback 回归通过。

### A4：Artifact 收口

交付：

- 更新 `CURRENT_ARCHITECTURE.md`、`docs/handbook.md` 和相关协议文档。
- 完成 generation 故障注入、旧 current 保留和 READY rollback 演练。
- 运行本方案第 8 节全部门禁。
- 记录是否保持 protocol/release 不变；若有升级，必须引用独立批准的迁移方案和证据。

A4 完成前不得开始 Engine Registry 代码迁移。

### B1：内置 Engine Registry

交付：

- 新增不可变 built-in registry，完整登记当前五个 engine。
- `compose_engine()` 改为 lookup，保持函数签名、错误类型和惰性导入。
- 配置校验改为消费只读 catalog view，删除第二份手写 ID 白名单。
- 保持当前 engine ID、mode、策略加载和结果合同不变。

退出条件：五引擎特征测试、配置测试和 runtime import footprint 全部通过。

### B2：通用 capability 收敛

交付：

- 将 supported modes、requires strategy、decision kind 的重复判断收敛到 registration。
- 保留真正的领域分支，不使用通用 callback 包装单一调用点。
- CLI、D4 工具或 Web 若展示 engine 列表，只读取稳定 catalog view。
- 增加 registry 冻结、重复 ID、factory identity、无导入副作用和确定性顺序测试。

退出条件：`legacy/slot/slot_broker/broker/fixed_rebalance` 行为和输出 golden 不变，默认路径模块
预算不增加。

### B3：外部扩展就绪审计

B3 只产出差距清单，不交付插件机制。以下条件全部满足后才能另立方案：

- 至少一个具名真实消费者和一个可运行的自定义 engine 原型；
- Artifact A0-A4 已完成，且自定义产物具备命名空间与 schema 所有权方案；
- 明确 engine API 版本、兼容周期、弃用和故障隔离责任；
- 明确自定义代码等价于受信任 Python 代码，不宣称沙箱；
- 明确安装包 allowlist、依赖锁定、供应链审计和部署权限；
- 评估进程隔离、超时、资源预算及数据库/凭据访问；
- 单独批准并修改 `docs/PRODUCT_BOUNDARY.md`；
- 保持 V2/V3 独立，不以插件名义接回主项目。

即使重开，也禁止目录扫描和普通配置任意 import。优先评估显式 allowlist 的 package entry point，
但该技术选择不在本方案中预先批准。

## 7. 兼容与回滚

### 7.1 Artifact

- 每个阶段保持旧 reader 可用，现有 generation 目录不原地改写。
- 发布失败沿用当前 fail-closed 行为，旧 `current.json` 不变。
- 不同时发布推断版和显式版 generation，不引入双 current 指针。
- A3 完成前保留兼容 adapter，便于按提交回滚；A4 后是否删除另做兼容审计。
- golden 不一致时先判定是否为排序、required、owner、schema 或 path 语义变化，不更新快照掩盖回归。

### 7.2 Engine

- `compose_engine()`、五个 ID 和现有配置值保持兼容。
- registry lookup 必须返回与原 factory 分支相同的 preset 和 `engine_id`。
- 不用长期 feature flag 保留两套 composition root；B1 应是单提交可回退的等价替换。
- 任一 engine 的决策、交易、成本、净值或 artifact golden 变化都视为行为变更，停止 registry 迁移。

## 8. 验证门禁

每个工作包先运行与改动直接相关的聚焦测试。A4 和 B2 收口至少执行：

```powershell
python -m pytest tests/test_artifact_generation.py tests/test_run_protocol_artifacts.py tests/test_stage_output_writer.py -q
python -m pytest tests/test_artifact_schema_versions.py tests/test_run_modes.py tests/test_config_validation.py -q
python -m pytest tests/test_backtest_session_service.py tests/test_runtime_import_footprint.py -q
python -m pytest web/tests -q
python -m ruff check backtest app core web tests
python -m mypy backtest/engines/contracts.py backtest/result/contracts.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/full_quality_gate.py --profile full --include-web-build --include-topn-slice
```

文档入口或产品边界变化追加：

```powershell
python -m pytest tests/test_documentation_contracts.py tests/test_import_boundaries.py -q
```

正式发布候选仍须遵守 `docs/full/release_candidate.md`：绑定 clean commit、输出 commit-specific JSON，
再运行 validator。dirty-worktree full gate 只能作为实施诊断。

质量硬条件：

- 不降低 statement/branch coverage 棘轮；新产品文件必须归组或具名排除。
- 不提高运行时模块预算、维护性大文件预算或复杂度预算。
- 默认 `legacy + curve` 不导入可选 engine 实现。
- Artifact manifest 确定性排序，engine catalog 展示顺序确定。
- 性能或 RSS 超预算时停止，不以更新 baseline 规避回归。
- 所有 generation 故障必须保持旧 current 可读。

## 9. 停止条件

出现下列任一情况时暂停当前工作包并先修订方案：

- 需要改变 manifest 持久结构、protocol version 或 release ID；
- 需要让 `core/` import `backtest/`；
- 需要开放目录扫描、任意 import、运行期可变 registry 或 Web 注册接口；
- 需要扩展 `ExecutionArtifacts` 或允许 engine 自带任意 writer；
- 旧 READY generation 无法读取或回切；
- 默认路径加载额外重模块，或性能/RSS 超出既有预算；
- 为通过测试必须降低覆盖率、复杂度、维护性或供应链门禁；
- 需要改变 V2/V3 隔离或当前产品安全边界。

## 10. 完成定义

Artifact 工作流完成必须同时满足：

- 所有生产 writer 显式提供 catalog key；
- 路径只用于验证，不再决定 semantic key；
- 生产路径推断调用为零；
- manifest、旧 generation、Web cache 和 rollback 兼容证据通过；
- 当前架构和使用/协议文档已同步。

Engine 工作流完成必须同时满足：

- 五个内置 engine 由一个不可变 registry 登记；
- compose、config validation 和展示/工具消费同一只读 catalog view；
- engine 行为、结果、artifact、导入足迹和性能 golden 不变；
- 没有 external registration API、目录扫描或 entry point discovery；
- `docs/PRODUCT_BOUNDARY.md` 仍明确禁止未经单独批准的通用插件入口。

两个工作流完成、full gate 通过并回写 `CURRENT_ARCHITECTURE.md` 后，删除本活动计划及索引入口。
实现证据由 Git 历史和正式 release report 保存，不在活动文档树复制完成流水。
