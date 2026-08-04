# Docs Index

Status: active
Last verified: 2026-08-04

本页是主项目文档的唯一总入口。子系统细节由各自索引维护；已完成计划、旧审计和评分
快照不留在活动文档树中，需要时从 Git 历史取回。

## 从这里开始

- `docs/handbook.md` - V1 主项目的运行、配置、交易语义、缓存、Web 和验证手册。
- `docs/PRODUCT_BOUNDARY.md` - 产品保留面、排除面、Web 可信管理员威胁模型和防回潮规则。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前架构唯一事实源。
- `docs/architecture/V1_UNIFIED_BREAKING_CUTOVER_PLAN_2026-07-28.md` - 当前唯一活动的短工期代码计划；仅把
  manifest 现有 7 个产品的 Web curve/batch 路径切到 panel-only，实际迁移 4 个缺 hook 策略，不处理
  single、额外 Web 目录、状态台账、证据工具或发布控制。
- `docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md` - V1 清债最终分类和可恢复证据协议。

## 运行与验证

```powershell
python main.py
python -m web
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

涉及热路径、行情切片、缓存、状态机、净值、批量调度或 panel 路径时追加：

```powershell
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

固定回归组、完整门禁和各类专项验证以 `docs/handbook.md` 的“验证”章节为准，不在索引中
复制维护。

## 分类索引

- `docs/architecture/README.md` - 当前架构、唯一活动代码计划、维护性债务和长期约束。
- `docs/validation/README.md` - 数据、策略和长窗口验证协议。
- `docs/validation/external_validation.md` - 未来外部行情、全引擎配对、券商对账与资源报告的严格状态协议。
- `docs/agent/README.md` - Codex 单策略高速迭代入口，以及显式正式验证和兼容边界索引。
- `docs/strategy_field_dictionary.md` - V1 日线策略字段、单位、加载声明和保留列口径。
- `docs/public/README.md` - `jshs` 公开包文档；发行首页为 `docs/public/package_readme.md`，导出仓库同时保留可运行 CI 的约束与依赖审计文件。
- `docs/full/README.md` - 完整工作区交付说明；正式候选步骤由 `docs/full/release_candidate.md` 定义。
- `tools/README.md` - 工具脚本速查。
- `web/README.md` - Web 策略库、服务器策略管理、数据更新和 GitHub 更新运维。
- `web/docs/README.md` - Web 子系统规则和发布证据索引。
- `strategies/templates/README.md` - 单策略接口、按需能力、严格排序值合同，以及模板包/上下文 A/B
  的不同口径。
- `strategies/API.md` - 策略作者唯一公共 API、descriptor 生命周期、panel/PIT/参数工具与运行时能力边界。

## 历史与独立项目

- `docs/archive/README.md` - 已删除历史文档的 Git 取回方法和替代入口。
- `projects/engine_v2/README.md` - 独立 V2 项目，本轮不处理。
- `projects/engine_v3/README.md` - 独立 V3 项目，本轮不处理。
