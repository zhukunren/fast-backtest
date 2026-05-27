# Engine V2 Phase 2 CLI-only v2_shadow 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: repo-local CLI shadow adapter for V1 formal result + V2 shadow diff

---

## 1. 背景

截至当前，V2 已经先后完成：

- replacement lineage active-leaf-only control 语义；
- priority provenance / multi-leaf queue priority；
- control-order correctness hardening；
- lineage-total residual quantity policy。

这意味着 V2 当前已经具备：

1. 可运行且可解释的独立内核；
2. 一组已冻结的 baseline / regression；
3. 对 queue / residual / closeout 的最小解释字段。

下一步不应该直接滑向：

- `app/ / web/ / ai/` 主链接入；
- 默认引擎切换；
- 先把 `broker_report` / payload 做厚。

按既定顺序，替换窗口真正开始的第一步，应该是：

**只在 `projects/engine_v2/` 内实现一个 CLI-only `v2_shadow` 入口，让同一份固定输入同时驱动 V1 与 V2，并把最小 diff 落盘。**

---

## 2. 本轮目标

本轮只推进一个主线：

**实现 repo-local、CLI-only 的 `v2_shadow` 最小骨架。**

完成后应满足：

1. `projects/engine_v2/` 内有可直接调用的 shadow CLI 入口
2. 同一个固定 case 输入可同时驱动：
   - V1 正式结果
   - V2 shadow 结果
3. CLI 支持单 selector：
   - `v1`
   - `v2_shadow`
   - `v2`
4. shadow 运行后会把最小结果与 diff 落盘
5. diff 至少能按以下类别归因：
   - `expected_parity`
   - `intentional_divergence`
   - `bug`
   - `not_yet_supported`

---

## 3. 本轮范围

### 3.1 要做

1. 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 落地最小 CLI adapter
2. 提供 repo-local fixed case registry，先支持少量固定切片
3. 为 fixed case 提供 V1 runner + V2 runner 的最小桥接
4. 统一输出 shadow artifact：
   - case manifest
   - V1 result
   - V2 result
   - diff summary
5. 提供 `v1 | v2_shadow | v2` 三档 selector
6. 增加 CLI / shadow regression tests
7. 回写 README / 总计划 / 进度文档

### 3.2 明确不做

- 不改主项目默认入口
- 不接入 `app/ / web/ / ai/`
- 不做广义“所有 V1 输入都能自动翻译”的 adapter
- 不在本轮扩 diff-driven payload
- 不在本轮讨论默认切换

---

## 4. 目标合同

### 4.1 CLI selector 合同

本轮 selector 固定为：

- `v1`：只跑 V1，产出正式结果 artifact
- `v2_shadow`：V1 产正式结果，V2 同步 shadow，并落 diff
- `v2`：只跑 V2

当前 selector 只在 `projects/engine_v2/` CLI 内生效，不触碰主项目运行模式。

### 4.2 fixed case 合同

本轮 fixed case 先限制为：

- repo-local
- 可复现
- legacy single-symbol frame
- 可由同一输入同时驱动 V1 与 V2

首批只要求覆盖最小 next-open parity slice，不要求一次打通复杂 broker / app / web 输入。

### 4.3 最小 artifact 合同

每次 shadow run 至少落：

- `case_manifest.json`
- `v1_result.json`
- `v2_result.json`
- `shadow_diff.json`

其中 `shadow_diff.json` 至少要覆盖：

- `orders`
- `fills`
- `rejections`
- `ledger`
- `curve`

即使某一侧当前没有对应事实，也必须显式标成 `not_yet_supported`，不能静默缺失。

### 4.4 差异分类合同

diff 分类固定只允许：

- `expected_parity`
- `intentional_divergence`
- `bug`
- `not_yet_supported`

如果实施时发现还需要新分类，必须先改本文档，再改代码。

---

## 5. 涉及文件

预计涉及：

- `projects/engine_v2/pyproject.toml`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `docs/README.md`

如需新增 supporting module，也必须保持在 `projects/engine_v2/` 内。

---

## 6. 分步计划

1. 明确最小 case registry 与 V1/V2 runner 形状
2. 落地 CLI selector + artifact writer + diff classifier
3. 先补 1-2 个 fixed next-open parity slices
4. 补 CLI regression tests
5. 回写 README / 总计划 / 进度文档
6. 完成验证并提交保存

---

## 7. 实施进度

- [x] 已确认下一条主线收敛为 Phase 2 CLI-only `v2_shadow`
- [x] 已落盘本实施文档
- [x] fixed case registry 落地
- [x] CLI selector 落地
- [x] shadow artifact writer / diff classifier 落地
- [x] CLI regression tests 落地
- [x] 文档索引与总计划回写
- [x] 全量验证通过

当前结论：

- Phase 2 CLI-only `v2_shadow` 已完成，并冻结为只留在 `projects/engine_v2/` 内的 repo-local shadow adapter
- 下一条主线转入 `Phase 3 - diff-driven broker_report / replay / orderbook payload`

---

## 8. 验证记录

已执行并通过：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests/test_runner_pipeline.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

CLI smoke 已执行并通过：

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case legacy_next_open_hold --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_smoke
```

结果：

- `legacy_next_open_hold` shadow run 返回 `unexpected_diffs=0`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_smoke` 已清理

---

## 9. 风险与遗留项

1. 最大风险是把 Phase 2 做成“主项目 adapter 雏形”，导致边界提前失守
2. 另一个风险是 fixed case 选得过大，导致 shadow CLI 还没起步就背上完整 V1 输入翻译成本
3. diff 分类必须显式落盘，不能只打印到控制台
4. 当前 V1 runner 若缺少 orders / fills / rejections / ledger 事实，也必须显式标成 `not_yet_supported`

---

## 10. 完成状态

- [x] CLI-only `v2_shadow` 已可运行
- [x] selector 已支持 `v1 | v2_shadow | v2`
- [x] fixed case 已能同时驱动 V1 与 V2
- [x] shadow artifact 与 diff 已落盘
- [x] regression tests 已冻结
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存
