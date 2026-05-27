# Engine V2 status cleanup / tech-debt stop plan

**文档状态**: completed
**创建日期**: 2026-04-25
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: maintenance / status consolidation / artifact cleanup

---

## 1. 背景

上一轮 V2 主线已经把当前 gate 推到 `adapter_gate = ready`，同时继续保持 `rollout_gate = not_ready`。此时继续扩展 feature / gate 前，仓库已经出现三类维护风险：

- 当前状态分散在 `README.md`、`docs/README.md`、长计划文档、测试断言与 manifest contract 中。
- 本地 shadow / pytest / manual 输出目录累计较多，本轮盘点到 `65` 个候选临时目录，约 `247.36 MB`。
- 文档与代码结构开始显著膨胀：`docs/*.md` 盘点时约 `116` 份，`src/engine_v2/adapters/cli.py` 当前约 `12615` 行。

用户明确要求整理当前 V2 状态、清理过时文档和临时文件，并判断是否需要先停下 V2 孵化进度处理技术债和结构债。

---

## 2. 目标

本轮目标是做一个有边界的维护收口，而不是继续扩展运行语义：

1. 落一份当前 V2 状态快照，作为下一轮沟通入口。
2. 把 docs 入口从长历史流水账压缩为“当前入口 + 历史索引”。
3. 清理 repo-local 临时产物，并补上 V2 子项目本地忽略规则。
4. 给出是否暂停 feature 孵化、优先处理技术债 / 结构债的明确判断。

---

## 3. 本轮范围

- 新增 `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`。
- 新增 / 更新 `docs/ARCHIVE_INDEX.md`，把历史计划文档降级为审计索引，而不是当前事实入口。
- 精简 `README.md` 与 `docs/README.md` 的当前入口。
- 更新 `projects/engine_v2/.gitignore`。
- 删除 `projects/engine_v2/` 下未被 git 跟踪的 `.tmp*` / `tmp*` / `manual_*` / `out/` 本地运行产物。

---

## 4. 非目标 / 不做项

- 不修改 runtime、ledger、execution、portfolio 或 gate 语义。
- 不打开 production runtime surface、default entrypoint 或主项目消费者入口。
- 不重构 `adapters/cli.py` 大文件；本轮只记录结构债，后续单独开 refactor mainline。
- 不批量删除已跟踪历史计划文档；这些文件仍是审计链路，先通过索引与状态文档降级。

---

## 5. 涉及文件

- `projects/engine_v2/.gitignore`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_STATUS_CLEANUP_TECH_DEBT_PLAN_2026-04-25.md`

---

## 6. 分步计划

1. 盘点 git 状态、临时目录、文档规模与主要大文件。
2. 新增状态快照与本计划文档。
3. 精简 README / docs index，并补历史文档索引。
4. 删除明确未跟踪的本地运行产物。
5. 执行 smoke / contract 验证。
6. 回写本计划最终状态并提交本轮 V2 维护改动。

---

## 7. 实施进度

- [x] 完成盘点：`adapter_gate = ready`、`rollout_gate = not_ready`；临时目录约 `247.36 MB`；主要结构债集中在 `adapters/cli.py` 与历史计划文档入口。
- [x] 新增当前状态快照。
- [x] 精简 docs 入口并生成历史索引。
- [x] 清理本地临时产物并补 `.gitignore`。
- [x] 执行验证。

---

## 8. 验证方式

```powershell
python -m py_compile src/engine_v2/adapters/cli.py tests/test_cli_shadow.py
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_status_cleanup
python -m pytest tests -q -p no:cacheprovider --basetemp tmp_pytest_status_cleanup_full
```

如需确认 manifest gate：

```powershell
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_status_cleanup
```

---

## 9. 风险与遗留项

- `src/engine_v2/adapters/cli.py` 已经承担 case registry、V1 bridge、runner、artifact writer、gate assessment 多重职责，后续应优先拆分。
- `docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md` 与 `docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md` 等长文档仍保留为审计历史，不再作为当前状态入口。
- 当前清理只处理未跟踪本地运行产物；如未来需要保存证据，应先固化为测试 fixture 或文档引用，再清理输出目录。

---

## 10. 完成状态

本轮维护已完成：

- 新增 `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`，明确 `adapter_gate = ready`、`rollout_gate = not_ready` 与 debt-stop 判断。
- 新增 `docs/ARCHIVE_INDEX.md`，把旧计划文档降级为 historical audit docs；`docs/README.md` 已从长流水账压缩为当前入口。
- 精简 `README.md`，只保留当前 gate、允许 / 禁止 surface、quick checks 与文档策略。
- 更新 `.gitignore`，补齐 `/out/`、`/.tmp*/`、`/tmp*/`、`/manual_*/`。
- 已删除 66 个 repo-local 临时 / 手工 / pytest / shadow 输出目录，约 247.39 MB；验证后产生的临时目录与 `__pycache__` 也已清理。

验证记录：

- `python -m py_compile src/engine_v2/adapters/cli.py tests/test_cli_shadow.py` -> 通过。
- `python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_status_cleanup_gate2` -> 通过，`1 passed, 2 warnings in 371.91s`。
- `python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_status_cleanup_runtime` -> 通过，`2 passed, 4 warnings in 0.61s`。
- `python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp tmp_pytest_status_cleanup_core` -> 通过，`18 passed, 36 warnings in 0.62s`。
- 文档 smoke 脚本确认 `README.md`、`docs/README.md`、`ENGINE_V2_CURRENT_STATUS_2026-04-25.md`、`ARCHIVE_INDEX.md` 的关键链接 / gate token 存在 -> 通过。
- `python -m pytest tests -q -p no:cacheprovider --basetemp tmp_pytest_status_cleanup_full2` -> 未完成；运行 20 分钟后超时，已停止该 pytest 进程，未得到 pass/fail 结论。
