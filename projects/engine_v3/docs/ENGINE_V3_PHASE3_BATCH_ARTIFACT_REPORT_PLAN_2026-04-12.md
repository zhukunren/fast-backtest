# Engine V3 Phase 3 Batch Artifact Report Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在补完 fixture-backed batch research runner 之后的下一轮实施文档。

上一轮已经让 V3 具备：

- 多模板批量编译
- fixture 数据上的批量研究
- 排名与失败项汇总
- CLI `run-fixture-batch`

但当前批量结果还只停留在 stdout JSON。

这对测试足够，但对后续 benchmark-first 孵化不够，因为：

- 没有稳定的本地 artifact 落点
- 没有固定的 machine-readable / human-readable 报告产物
- 后续很难把不同批次做留痕与比对

因此，本轮只补最小 batch artifact/report 输出。

## 2. 本轮目标

本轮只做以下最小交付：

1. 为 batch report 增加稳定的 artifact writer
2. 输出 JSON + top-results JSON + markdown summary
3. 让 CLI `run-fixture-batch` 可选写出这些 artifacts
4. 保持路径、文件名、输出结构简单稳定

## 3. 本轮边界

### 3.1 做什么

- 新增 batch artifact writer
- 允许 `run-fixture-batch --output-dir ...`
- 在 stdout payload 中带回 `artifact_paths`
- 冻结最小 markdown summary 口径

### 3.2 不做什么

- 不做数据库写入
- 不做复杂 experiment registry
- 不做自动时间戳目录管理
- 不做 HTML 报告
- 不做正式 benchmark runner

## 4. 设计原则

- `artifact first, registry later`：先把稳定产物写出来，再谈更重的 registry
- `machine + human`：至少同时有 JSON 与 markdown
- `same payload`：文件写盘内容尽量复用现有 batch report，不再另造一套结构
- `local only`：当前仍然只服务 V3 本地孵化

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/research/reporting.py`
- 更新 `projects/engine_v3/src/engine_v3/research/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_batch_reporting.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 回写本轮结果到本文档

## 6. 最小 artifact 设计

输出目录下至少写入：

- `batch_report.json`
- `top_results.json`
- `summary.md`

其中：

- `batch_report.json` 保存完整批量结构化结果
- `top_results.json` 保存裁剪后的 top_n 结果
- `summary.md` 提供最小人工阅读摘要

## 7. 风险与控制

### 风险 A：报告结构与 stdout 脱节

控制：
- 写盘直接复用 `BatchResearchReport.as_dict()`

### 风险 B：过早设计复杂产物体系

控制：
- 固定三类文件即可，不再继续扩展

### 风险 C：CLI 逻辑继续膨胀

控制：
- 写盘逻辑抽到独立 writer，CLI 只做参数转发

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/research/reporting.py`
- [x] 更新 `src/engine_v3/research/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_batch_reporting.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 9. 实际结果

本轮完成后，V3 的 fixture batch research 已经不再只停留在 stdout，而是具备了稳定的本地 artifact/report 输出。

实际交付如下：

- 新增 `write_batch_report_artifacts()`，把 batch result 写成三类固定产物：
  - `batch_report.json`
  - `top_results.json`
  - `summary.md`
- 新增 `BatchArtifactPaths`，统一回传 artifact 路径
- CLI `run-fixture-batch` 新增可选 `--output-dir`
- 当指定 `--output-dir` 时，stdout payload 现在会带回 `artifact_paths`
- 新增 `projects/engine_v3/tests/test_batch_reporting.py`，并补了 CLI artifact 写盘回归

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `36 passed`

## 10. 本轮结论

- V3 现在已经有了最小 batch contract，也有了最小 batch artifact contract
- 这让后续 benchmark-first 孵化不必再依赖控制台输出，而可以开始基于稳定 JSON/Markdown 产物做留痕和比较
- 当前仍保持在 local fixture 范围，没有提前引入更重的 experiment registry 或正式 benchmark runner

## 11. 退出条件

满足以下条件后，本轮结束：

- batch report 可写出稳定 artifact
- CLI 可通过 `--output-dir` 输出 artifacts
- JSON / top-results / markdown summary 全部落盘
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动
