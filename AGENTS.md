# Agent 指南（去重版）

本文件只保留**代理执行需要的规则与注意事项**，避免与 `docs/handbook.md` 重复。
系统概览与配置细节请优先参考：
- `docs/handbook.md`
- `docs/README.md`（文档索引）
- `docs/management_report_2026-02-11_final.docx`（管理层汇报，简版）
- `docs/management_report_2026-02-11_fixed_v2.docx`（管理层汇报，长版）

---

## 1. 代码风格与命名

- Python 4 空格缩进，UTF-8 文件
- 避免日志中使用 emoji（Windows 控制台编码风险）
- 使用 `snake_case`；文件名尽量描述性

---

## 2. 确定性要求

- 所有文件列表必须排序：`sorted(os.listdir(...), key=str.casefold)`
- 任何 `shift()`/rolling 之前必须按 `trade_date` 排序

---

## 3. 测试与回归建议

- 修改合并/交易逻辑后，必须提供**可复现验证**
- 本项目性能敏感；每次代码或架构修改后必须运行性能测试：
  ```
  python tools/perf_smoke.py
  ```
- 若改动触及热路径、行情切片、缓存、状态机、净值、批量调度或 panel 路径，还需补充：
  ```
  python tools/hotpath_smoke.py
  ```
- 推荐固定日期切片对比：
  ```
  python tools/check_topn_slice.py --date 2025-05-16 --top 10
  ```
- 无 DB 时优先跑离线 smoke：
  ```
  python tests/test_offline_smoke.py
  ```

---

## 4. 配置与安全

- 秘钥与密码不要提交到 git
- `CLEAR_ALL_TABLES=1` 现仅清理 `config.paths.*` 输出目录内的 CSV/XLSX（更安全）
- `FAST_PIPELINE=1` 默认内存模式，不落盘
- `require_next_bar=0` 仅放行缺行情/缺 next_bar（记录告警），但仍会过滤停牌/无量与涨跌停

---

## 5. 文档更新规则

文档变更时需同步更新：
- `docs/README.md`（索引）
- 如涉及使用方式，更新 `README.md`
- 如涉及验证/协议，更新 `docs/validation/pydantic.md`

---

## 6. 快速指引

完整项目与流程说明在：
- `docs/handbook.md`
  - 控制台 TAG 汇总与日志细节说明也在该文档
