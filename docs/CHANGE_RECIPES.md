# Change Recipes

Status: active
Authority: reference
Source of truth: `config/change-impact.json`

本页是验证路由的可读说明。实际变更路径由
`python tools/verify_changed.py` 读取 `config/change-impact.json`，并合并 `config/module_inventory.json` 中工具登记的验证归属后计算；如果本页与脚本输出不一致，
以脚本输出和 manifest 为准。

2026-09-09 常驻增量运行时重构的临时执行节奏已经结束；历史授权保留在
[`Luna 执行方案`](architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md)。
当前变更使用下述日常路由与 `AGENTS.md`，不再沿用开发期延期规则。

## 默认流程

仓库内 projects/strategy_lab 的改动路由到专用 strategy_lab 回归，并保留作者门禁、
离线 smoke、perf/hotpath quick。required CI 同时安装子项目并运行其回归，原有门禁不减少。
批量运行与证据边界见 [子项目验证](../projects/strategy_lab/docs/validation.md)。

```powershell
# 规划当前工作树（默认不启动重型 gate）
python tools/verify_changed.py

# 执行可以自动化的本地 gate；策略目标回测等手工项会明确列出
python tools/verify_changed.py --execute

# 规划当前分支相对 base 的提交差异，并包含当前工作树改动
python tools/verify_changed.py --base origin/main
```

每次有变更时，CI 仍运行 `.github/workflows/full-ci.yml` 的完整产品 `required` 门禁。路径规则不能让
required CI check 消失；它们只负责降低本地反馈成本。canonical 性能和外部证据合同由独立
`additional` 定时/手工工作流运行，不参与普通 push/PR 的产品阻塞结果。

push/PR 工作流统一通过 `full_quality_gate` 执行 lint、格式和发布审计，不在外层重复运行。
维护性检查仍执行：1200 行和复杂度 30 的硬限保留，500 行存量与低阈值复杂度总量只报告增长告警；
指标改善不要求同步修改预算。模块、工具、测试和公共入口数量由 inventory 审计实时统计，不作为精确匹配门禁。

所有 Python 变更追加 `python_format`（Ruff `format --check`），前端变更追加
`frontend_format`（Prettier `format:check`）。`.editorconfig`、`pyproject.toml` 和前端格式/依赖
配置变更覆盖两侧格式检查。格式规则和修复命令见 `docs/handbook.md`“验证”；这些检查不替代
矩阵中的运行、作者能力、覆盖率或性能验证，也不修改 required CI 的原有门槛。

本地 Python 格式检查只选择本次存在的变更源码；格式配置变化仍检查完整源码根，required CI 仍检查
全仓格式。只有 Git 确认的纯策略删除，才把无法执行的目标回测替换为当前目录、描述合同和 CLI 配置引用
检查；Web 回归与 full CI 保留。未确认的缺失路径继续 fail closed；混合新增/修改只列真实待回测目标。

`plugins/jshs-strategy-research/skills/strategy-research/**` 与仓库本地策略 skill、模板使用相同
authoring surface 验证；公开作者合同和普通/原生提示回归纳入完整 `llm_authoring_gate`。

所有列出的 curve/assess smoke 都会物化本地价格、`stock_basic.csv` 和 `trade_calendar.csv` fixture，
不要求 TuShare token。真实回测使用 panel 同目录的两个 sidecar；需要指数行情的策略还要求可访问
AkShare，或在 `LOCAL_DATA_DIR` 中提供确定性指数 fixture。

固定 TopN gate 会优先读取配置中的 `SIGNAL_DATA_DIR`，再读取标准 pipeline/compare 输出目录；没有
真实 `merged_signals.csv` 时，`verify_changed --execute` 会把 TopN 保留为人工环境项，不会把缺少输入
误判为代码通过或代码失败。

## 变更矩阵

| 改动面 | 本地默认验证 | CI / 发布验证 |
| --- | --- | --- |
| `strategy_library/{generated,builtin,custom,validated}` 策略 | 本轮真实目标回测；Ruff 只作诊断 | full CI |
| 模板、scaffold、authoring API、Codex 工具 | `llm_authoring_gate` + 定向测试 | full CI |
| panel、行情切片、缓存、状态机、净值、批量调度 | offline smoke + `perf_smoke --quick` + `hotpath_smoke --quick`；选择/净值变化追加 TopN | required 产品 CI；additional canonical 性能协议 |
| 引擎入口、成交报价与交易约束 | `execution_contract` 检查注册表覆盖、报价、批量行情、待卖重试与风控回补 | required pytest 回归 |
| PIT snapshot、股票池、行业、公司行为或辅助数据合同 | PIT truth-table + `data_quality_audit --target pit-dataset` + offline smoke；选择/净值变化追加 TopN | required 产品 CI；新 snapshot 需独立 data identity/evidence |
| 其他 V1 框架或数据运行时代码 | 定向测试 + offline smoke + `perf_smoke --quick` | required 产品 CI；additional canonical 性能协议 |
| Web 后端/API/catalog | `web/tests`；metadata/runtime 还需 `perf_smoke --quick`、`hotpath_smoke --quick` | full CI；前端发布时包含 build |
| `web/frontend` | frontend unit | full CI；发布时包含 coverage/build/bundle audit |
| 配置、schema、依赖约束 | 配置合同 + offline smoke | full CI |
| active docs、handbook、架构和索引 | 文档合同测试 | full CI |
| 测试文件 | changed test files | full suite + coverage |
| release、rollback、论文或外部数据证据 | 不作为普通日常步骤 | additional gate；`full --gate-set all`、必要时 TopN/D4 |
| 未映射路径 | fail closed，运行本地 `full_quality_gate --profile quick --gate-set required` | required 产品 CI |

Web 结果语义比较使用稳定 digest。它只比较金融事实和用户可见回测结果，不比较 generation 身份、
临时路径、运行时间或独立的市场状态展示统计：

```powershell
python tools/compare_web_result_digest.py capture --library-root <library-root> --output <digest.json>
python tools/compare_web_result_digest.py compare --baseline <baseline.json> --candidate <candidate.json> --output <compare.json>
```

Web cache 使用 immutable generation。新运行始终从当前 `RunResult` 发布结果；已有 generation 仍可通过
管理命令审计或回切，不参与新运行的结果生成。

显式 PIT snapshot 使用 `[panel] pit_snapshot_root/pit_snapshot_id/pit_snapshot_version`。普通组合启用
ST 过滤时，运行身份记录 panel 的历史名称口径和行情版本。PIT 数据必须带 `effective_from`、`effective_to` 和 `available_at`，缺字段、
未来可见时间、重复键、非法有效期或 hash 不一致时 fail closed。

## 不变量

- generated 策略普通迭代以本轮真实目标回测为验证；无效回测不得保存为合格结果。
- authoring gate 不能由单个 compile 或单个策略回测替代。
- canonical `perf_smoke` / `hotpath_smoke` 基线只能由正式默认协议更新；本地规划器不会自动更新基线。
- `--quick` 只验证命令、输入和测量链可完成，不提供性能回退证明；canonical baseline 比较仍由 CI/release 的默认协议完成。
- D4 是 release/rollback 协议，不是普通 Markdown、配置或论文编辑的默认步骤。
- unknown 或高风险路径不允许静默降级为“无需验证”。
- P5 结构与期末估值按 [验证合同](validation/pydantic.md#审计入口) 运行边界、TopN、账户与配置回归，
  并运行 `python tools/audit_complexity.py` 和 `python tools/audit_maintainability.py`；不能提高硬限来恢复通过。

## 规则维护

规则的可选 `test_files` 声明对应的 pytest 文件。规划器把命中的专项与本次改动的测试去重，一起交给 `changed_tests`，JSON 计划中的 `test_files` 列出实际选择。专项文件缺失会导致规划失败。只改槽位报价投影、在线行情采集或 Web 租约实现也会触发这些测试。助手会话和净值图手势分别由 Web 与前端测试覆盖。

`core/array_ops.py`、`core/panel_native.py` 及拆分后的 `panel_contracts`、`panel_storage*`、
`panel_views`、策略 native 计算、`quant_runtime/**`、
风险执行/费用和 Web 特征公式同属热路径。共享数值变化须比对两侧输出。引擎风险变化须覆盖注册表中
与该规则适用的模式及费用、风险组合。完整作者门禁不由这些定向检查替代。

决策/引擎装配、成交约束/账本/持仓报价、`engine_batch*`、`market_data*` 和常驻批量
调度/worker/账本也按热路径选择 offline、perf/hotpath quick 和 TopN 验证，不能因模块拆分后
只命中通用框架或作者规则而遗漏。公共作者实现、模板和单点登记的作者工具同时选择完整
authoring 与 perf quick；generated 策略普通迭代仍以本轮真实目标回测为验证。
`tests/test_verify_changed.py` 按这些实际职责逐路径检查必要门禁，并保留未知路径、工具登记和
generated 策略不额外触发性能 smoke 的回归。
Web 策略生产位于 `web/domains/codex/`，后台任务位于 `web/tasks/`，策略库的 Web 用例位于 `web/tests/library/`。迁移工具实现时同时更新 `config/module_inventory.json` 与对应的专项路径规则，再用 `verify_changed.py --paths <新路径>` 核对门禁。

`core/factor_authoring.py`、因子 authoring 实现和可选 Web 模板/组合工厂属于公共作者能力，
规划器必须选择完整 `llm_authoring_gate`；Web 工厂同时执行 Web 回归。完整作者门禁与
`factor_research_gate` 共用因子测试清单，覆盖模板 HTTP、脚手架和定义比较。

新增代码边界时先修改 `config/change-impact.json`，再补充
`tests/test_verify_changed.py`。公共 CLI、facade 或 compatibility 的入口归类和路径变化还必须同步
`config/module_inventory.json`；route 等对外行为变化由对应 surface 合同测试验证，数量自动生成。文档入口同步更新 `docs/README.md`；涉及使用方式时同步更新根目录
`README.md` 和 `docs/handbook.md`。

工具特殊作者路由只在模块清单的 `change_rule` 登记，维护性范围同条记录声明；`tools/INDEX.md` 使用 `audit_module_inventory.py --write-index` 生成。
