# Docs Index

Status: active
Last verified: 2026-07-25

本页是主项目文档的唯一总入口。子系统细节由各自索引维护；已完成计划、旧审计和评分
快照不留在活动文档树中，需要时从 Git 历史取回。

## 从这里开始

- `docs/handbook.md` - V1 主项目的运行、配置、交易语义、缓存、Web 和验证手册。
- `docs/PRODUCT_BOUNDARY.md` - 产品保留面、排除面和防回潮规则。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前架构唯一事实源。
- `docs/architecture/V1_DEBT_ARCHITECTURE_IMPLEMENTATION_PLAN_2026-07-24.md` - 当前唯一活动清债计划；`WP-00`、`WP-01`、`WP-02`、`WP-10`、`WP-11`、`WP-12`、`WP-13`、`WP-14`、`WP-20`、`WP-21`、`WP-22` 已完成，下一项为 `WP-23`。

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

- `docs/architecture/README.md` - 当前架构、维护性债务和活动实施计划。
- `docs/validation/README.md` - 数据、策略和长窗口验证协议。
- `docs/agent/README.md` - Codex-only 策略工作流及兼容入口边界。
- `docs/public/README.md` - `jshs` 公开包文档。
- `docs/full/README.md` - 完整工作区交付说明。
- `tools/README.md` - 工具脚本速查。
- `web/README.md` - Web 策略库、服务器策略管理、数据更新和 GitHub 更新运维。
- `web/docs/README.md` - Web 子系统规则和发布证据索引。
- `strategies/templates/README.md` - 策略模板与自检合同。

## 历史与独立项目

- `docs/archive/README.md` - 已删除历史文档的 Git 取回方法和替代入口。
- `projects/engine_v2/README.md` - 独立 V2 项目，本轮不处理。
- `projects/engine_v3/README.md` - 独立 V3 项目，本轮不处理。
