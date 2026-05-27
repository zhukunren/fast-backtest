# Engine V2 docs active/archive status cleanup plan

**文档状态**: completed
**创建日期**: 2026-05-01
**完成日期**: 2026-05-01
**适用范围**: `projects/engine_v2/docs/`
**主线类型**: debt-stop / docs hygiene

---

## 1. 背景

当前 `docs/README.md` 与 `ARCHIVE_INDEX.md` 已经区分了“当前入口”和“历史审计”，但 `docs/` 目录内仍残留多份历史文档的 `**文档状态**: active` / `active draft` / `Draft` 标记。结果是：

- 通过 `rg "文档状态.*active"` 搜索时，历史文档与当前入口混在一起。
- 某些历史计划实际上已经完成或已被后续 closure 文档取代，但状态字段仍像当前生效文档。
- 用户和后续代理仍可能把历史计划误读成当前 gate 事实。

当前状态快照已明确把 docs active / archive 收口列为下一步清债项；本轮只处理状态语义与入口约定，不物理移动文档。

---

## 2. 目标

1. 明确哪些文档允许保留 `active*` 状态，哪些历史文档必须降级为非 active 状态。
2. 规范 `docs/` 中 stale `active` / `draft` 状态字段，减少“历史文档像当前事实”的误读风险。
3. 保持文件路径不变，不触碰历史审计链路与交叉引用路径。
4. 更新 README / docs index / current status / archive index，使后续入口判断一致。

---

## 3. 本轮范围

- 新增本轮实施文档，记录 active/archive 状态规则。
- 更新 `ARCHIVE_INDEX.md`、`docs/README.md`、`README.md`、`ENGINE_V2_CURRENT_STATUS_2026-04-25.md` 的状态约定。
- 将历史文档中的 stale `active` / `active draft` / `Draft` 状态改为非 active 状态：
  - `completed`
  - `historical planning note`
  - `historical assessment`
  - `historical draft`
  - `historical baseline audit`
- 不做物理移动。

---

## 4. 非目标 / 不做项

- 不删除、不重命名、不迁移历史文档到 `docs/archive/`。
- 不改历史文档正文中的事实描述、验证记录或结论。
- 不调整任何 runtime / execution / gate 代码。
- 不打开 rollout。

---

## 5. 涉及文件

- `docs/ENGINE_V2_DOCS_ACTIVE_ARCHIVE_STATUS_PLAN_2026-05-01.md`
- `docs/ARCHIVE_INDEX.md`
- `docs/README.md`
- `README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- 若干历史 docs 的状态字段

---

## 6. 分步计划

1. 盘点 `docs/` 内残留的 stale `active` / `draft` 状态文件。
2. 统一更新这些历史文档的 `文档状态` 字段。
3. 更新当前入口文档，明确只有当前快照 / archive index / workflow rule 保留 active 状态。
4. 跑文档 smoke，确认关键入口和 token 可检索。
5. 提交保存本轮 docs 收口。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] stale active/draft 状态盘点完成。
- [x] 历史文档状态字段更新完成。
- [x] 当前入口文档更新完成。
- [x] 文档 smoke 完成。

---

## 8. 验证记录

已执行：

```powershell
Get-ChildItem docs -Filter *.md | ForEach-Object { $first = Get-Content $_.FullName -TotalCount 5; $status = ($first | Select-String "\\*\\*文档状态\\*\\*:").Line; if ($status -match '^\\*\\*文档状态\\*\\*:\\s*(active|Draft|active draft|active planning note)') { Write-Output ($_.Name + '|' + $status) } }
rg -n "ARCHIVE_INDEX|active snapshot|active index|historical" README.md docs/README.md docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md docs/ARCHIVE_INDEX.md -S
git diff --check -- README.md docs/README.md docs/ARCHIVE_INDEX.md docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md docs/ENGINE_V2_DOCS_ACTIVE_ARCHIVE_STATUS_PLAN_2026-05-01.md docs/*.md
```

结果：

- 逐文件头部状态行盘点确认：当前应保留 active 状态的只剩 `ENGINE_V2_CURRENT_STATUS_2026-04-25.md`、`ARCHIVE_INDEX.md` 与 `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`。
- 历史 docs 中原先残留的 `active` / `active draft` / `Draft` 状态已按完成态或 historical 态降级，不再把历史计划暴露成当前入口。
- `README.md`、`docs/README.md`、`ARCHIVE_INDEX.md` 与当前状态快照已统一 current-vs-history 角色说明。
- `git diff --check` 通过，未引入文档格式问题。

---

## 9. 风险与遗留项

- 某些历史文档虽然已经不是当前入口，但仍可能被后续文档引用；本轮只改状态字段，不改路径。
- `docs/*.md` 数量仍然很大；本轮主要解决“状态误导”，不解决物理存放密度问题。
- 若后续决定真的迁移到 `docs/archive/`，仍需单独一轮处理交叉引用与 smoke。

---

## 10. 完成状态

已完成。docs active/archive 状态已收口：当前入口压缩到 `README.md` / `docs/README.md` / 当前状态快照，`ARCHIVE_INDEX.md` 只承担历史审计，非当前入口历史文档不再保留 stale `active` / `draft` 状态。
