# Docs Index

Status: active
Last verified: 2026-07-23

本索引只列当前导航入口。历史计划、旧审计、已完成修复记录和 superseded 方案统一从 `docs/archive/README.md` 进入。

## Read First

- `docs/ACTIVE_ENTRYPOINTS.md` - 日常最短入口和验证命令。
- `docs/handbook.md` - 主项目使用手册：运行、配置、目录、策略、验证。
- `docs/internal_workspace.md` - 内部主仓入口、V1 语义、性能路径和验证命令。
- `docs/agent/CODEX_ONLY_WORKFLOW.md` - Codex-only 策略生成、sealed protocol 预注册、campaign 与 holdout 主合同。
- `paper/README.md` - 进行中的论文工作区总入口；区分 A 股因子审计论文与 control-plane 论文，并记录冻结路径和生成物边界。
- `paper/control_plane/README.md` - SCI 论文证据入口：已完成的 120-source 探索性审计、可哈希复核的 120 份 exact-source corpus 和匿名审稿包，以及尚未执行的 2-provider x 60-task x 2-replicate x 3-arm 官方 API 确认设计；A002k 已完成凭据治理前置并授权 authenticated catalog GET，DeepSeek 与 Qwen 的 dated fresh catalogs 均已保留并通过本地双 provider 配对门禁。A002l 将历史 bundle 001 与 corrected rebuild 001b 保留为不可用于外部登记/A003/推断的审计历史；包含 A002l 的 29-entry numbered successor bundle 002 已在本地构建并通过 source-rebuild 验证，但真实外部登记、独立 custodian/reviewers、A003、schedule 和 720-cell campaign 均未完成。包含正式 runner、严格分析器、盲审链、确定性外部预注册工具和版本化治理记录；不包含盈利声明，V2 不参与论文证据。
- `paper/control_plane/MANUAL_OFFICIAL_API_EXECUTION_PLAN.md` - 由作者后续人工执行的官方 provider 实验门禁与命令顺序；当前仅是计划，不代表 Qwen/DeepSeek 正式生成、外部登记或独立人员承诺已经完成。

## Current Indexes

- `docs/architecture/README.md` - 当前架构事实、边界和架构归档入口。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前真实架构。
- `docs/architecture/COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md` - V1 装配式核心重构立项与 D4 验收合同；D0-D3、Web 14/14 与 rollback 已通过，Attempt 3 因三引擎 wall/decision CI inconclusive 返回 failed；本地 calendar、CPU affinity/有效性 guard 已冻结并有单 engine smoke，D4 in progress；D5 not started。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - 硬红线、500 行/复杂度 15 存量债务棘轮、默认运行时导入预算、活动结构项目和重新引入规则。
- `docs/architecture/PROJECT_9_SCORE_READINESS.md` - 9 分目标边界、性能预算、运行前后工作树身份门禁和剩余风险。
- `constraints-ci.txt` - CI 与发布证据环境的直接及传递依赖精确版本。
- `tools/audit_ci_constraints.py` - 当前安装依赖闭包与精确约束一致性审计。
- `tools/audit_complexity.py` - 复杂度 30 硬红线和复杂度 15 存量债务棘轮。
- `tools/audit_frontend_bundle.py` - 基于 Vite manifest 的 500 KB JavaScript chunk 门禁。
- `tools/inspect_run_artifacts.py` - 校验旧 run metadata/protocol 文件或当前/指定 immutable generation。
- `tools/manage_artifact_generations.py` - 列出、校验并原子回切 READY generation；不切换 engine runtime。
- `tools/v1_d4_release_evidence.py` - 运行已冻结的 D4 五引擎正式证据协议；默认 32 对、合同最低 15 对，并以本地 calendar identity、同逻辑 CPU 和运行期 CPU 有效性 guard 拒绝噪声样本。Attempt 3 仍为 failed；新单 engine 报告仅为 smoke。
- `docs/public/README.md` - `jshs` 公开包 alpha 用户文档入口。
- `docs/public/public_repository.md` - 公开仓库固定导出形态与发布边界。
- `docs/strategy_field_dictionary.md` - 策略字段、单位、`required_fields/price_columns` 分工、行情不变量、多横截面 rank/市场宽度聚合契约和 AI 生成策略注意事项。
- `docs/validation/README.md` - 校验文档索引。
- `docs/validation/long_window.md` - 固定真实数据窗口的夜间验证前置条件与产物。
- `docs/validation/performance_budget.example.json` - 性能预算示例。
- `tools/build_validation_protocol.py` - rolling / walk-forward 诊断窗口生成器；不会自动赋予 OOS 身份。

## Specialized Indexes

- `docs/agent/README.md` - Codex-only 策略生成、验证和晋级边界索引。
- `docs/agent/CODEX_ONLY_WORKFLOW.md` - 当前唯一主动 agent 工作流；`tools/codex_strategy.py` 提供可信本地全核回测/验证入口，`tools/codex_campaign.py` 管理可选 campaign。
- `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md` - agent 单候选策略回测 runner 合约、结构化产物和建议字段语义说明。
- `docs/full/README.md` - 完整工作区交付入口：V1 CLI、Web、数据、策略库和 full gate。
- `strategies/templates/README.md` - rule-first AI 策略模板、运行时边界、功能选择和自检清单。
- `tools/README.md` - 工具脚本速查。
- `web/README.md` - Web 策略库、策略首页与回测详情页说明。
- `web/docs/WEB_CACHE_GENERATION_PLAN_2026-07-16.md` - Web cache generation、重建和恢复的实施与验收记录。

## Historical Records

- `docs/archive/README.md` - 历史文档入口。

## 独立项目

- `projects/engine_v2/README.md` - V2 独立项目入口。V2 不参与主项目 CLI、Web、配置或策略加载链。
- `projects/engine_v3/README.md` - V3 独立研究项目入口，同样不参与 V1 主调用链。

## 固定快速回归入口

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

`tools/run_curated_regression.py` 是固定快速回归入口的单点来源；需要查看底层 pytest 命令时使用 `--dry-run`。

## 性能和 smoke

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
python -m pytest tests/test_runtime_import_footprint.py -q
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

`tools/perf_smoke.py` 默认包含 warmup，并在唯一 fixture 子目录中正式采样 3 次；同时门禁 profile 回测内核耗时中位数和完整子进程树峰值 RSS 中位数。时间基线容忍 20%，RSS 基线容忍 5%，缺失或非法基线会直接失败；端到端耗时与最大 RSS 仍写入报告。`hotpath_smoke.py` 同样 fail closed：canonical schema 2 固定 3 轮、每轮 5 个样本、3 次预热、每批至少 100ms，以关闭循环 GC 后的墙钟作为比较指标并保留进程 CPU 诊断，rows、测量协议和四个 case 必须完全一致；缺失、损坏、漏 case 或非法耗时都会失败。只有显式 `--update-baseline` 才能刷新基线，普通 `--json-out` 不能覆盖 baseline。触及热路径时不要跳过该门禁。
