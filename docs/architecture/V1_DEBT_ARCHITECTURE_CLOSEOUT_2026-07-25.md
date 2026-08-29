# V1 Debt Architecture Closeout

Status: active evidence contract
Last verified: 2026-07-26

本文件只保存 V1 清债的收口分类和证据恢复协议，不恢复已完成的实施计划或工作包流水。

## 持久证据

最终 clean full-gate 报告保存在 annotated Git tag
`v1-debt-architecture-closeout-2026-07-25` 的完整 annotation 中。该 tag 必须满足：

- tag target 是报告 `identity.git.commit` 与 `identity_end.git.commit` 对应的同一 full SHA；
- annotation 是 `profile=full`、`gate_set=all`、通过 `validate_full_gate_report.py` 校验的完整 portable schema-v2
  JSON 报告，不是摘要或可变路径引用；
- 报告的起止 identity 均 clean、`identity_stable=true`，并包含 Web build 与 TopN 证据；
- annotation 使用 Python 摘要 token、`gate-tmp://` 和 `repo://`，递归扫描不得包含宿主绝对路径；
- tag 只在最终 validator 通过且工作树 clean 后创建；禁止移动、替换或复用该 tag 名称。

新 clone 获取 tags 后可恢复目标提交和报告：

```powershell
git rev-list -n 1 v1-debt-architecture-closeout-2026-07-25
git for-each-ref --format="%(contents)" refs/tags/v1-debt-architecture-closeout-2026-07-25
```

`output/tools/full_quality_gate/` 仍是本机运行输出，不纳入工作树。持久证据以 annotated tag
中的报告本体为准，从而避免“把报告提交后又改变被测 commit”的自引用问题。

## 结论分类

- `completed_offline_engineering_evidence`：工程实现、测试、覆盖率、类型检查、性能、热路径、
  TopN、Web build 和债务门禁均须在 tag target 上通过。
- `deferred_external_data`：完整真实数据偏差审计、正式全引擎 A/B、配对 RSS 和券商成交校准
  等待独立可信数据条件，不回填本轮历史证据。
- `not_production_capital_certification`：离线 fixture、TopN 和 full-gate 证据不构成实盘资金认证。

## 重开条件

tag 或 annotation 缺失、tag target 与报告身份不一致、报告校验失败、棘轮回退或兼容边界失守时，
必须建立新的修复工作包；不得改写本 tag 来伪装原始收口仍然有效。
