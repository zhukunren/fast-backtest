# Engine V2 shadow order-type / TIF runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补核心 execution runtime blind spot，优先冻结 `FOK` full-fill contract 与 later-bar `GTC` limit-cross contract，避免 replace-gate 只盯 summary/curve 与 target-resolution，而漏掉 order-type / TIF 级 runtime 差异

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_HIGHER_ORDER_MULTIBRANCH_ACTION_MATRIX_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 50`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 8`
- 已覆盖 `39` 类最小 parity blind-spot slice

最近几轮 fixed shadow 主要在补 terminal target-resolution / control-order blind spot，这条线已经把：

1. pure `missing / unsupported / future`
2. 两两 precedence
3. 三段式 multi-branch
4. higher-order multi-branch action invariance

基本收口成了更完整的 fixed evidence。

但这也暴露出一个新的结构性问题：

- 当前 fixed shadow 的 intentional-divergence，仍主要集中在 `price / depth / volume / rejection`
- replace-gate 还缺少 **order-type / TIF runtime contract** 的固定证据

尤其有两个高收益 blind spot：

1. **`FOK` insufficient depth**
   - V2 已有明确 full-fill-or-kill 合同
   - 但 fixed shadow 还没有把这条 runtime divergence 固定下来
2. **later-bar `GTC` limit cross**
   - V2 已有 pending `GTC` 跨 bar 持续尝试、直到 later bar 触发成交的合同
   - 但 fixed shadow 还没有把这条 runtime divergence 固定下来

如果这层不补齐，当前 fixed shadow 的边界仍然更像：

- “价格/流动性差异能看见”

而不是：

- “核心 order-type / TIF runtime contract 的替换风险也能看见”

---

## 2. 为什么这轮优先做它

当前剩余 blind spot 里，这条线收益最高，因为：

1. terminal target-resolution 的 fixed evidence 已经比较密，再继续补局部 classification blind spot 的边际收益在下降
2. `FOK` 与 later-bar `GTC` 都属于 V2 已经公开存在、但 shadow 尚未冻结的核心 execution contract
3. 这两类差异可能 **不一定拉开 end-equity / summary**，却会真实改变：
   - fill 是否发生
   - fill 发生在哪个 bar
   - rejection / pending / resting 的生命周期事实

这说明现有“边界”本身就不对：

- 如果把 fixed shadow 只当作 `summary/curve` 的替换监视器，那么很多真正的 execution contract regression 会被误判成“没差异”
- 真正应该冻结的边界不是“净值有没有变”，而是 **execution runtime contract 是否一致，或是否已被明确标注为 intentional divergence**

换句话说，replace-gate 的对象不只是结果值，而是：

- **订单何时可成交**
- **订单是否允许 partial fill**
- **订单在未成交时是否继续存活**
- **这些行为变化是否已有固定证据和明确理由**

---

## 3. 目标

**把 fixed shadow 再扩 2 个 intentional-divergence cases，补齐 `FOK` 与 later-bar `GTC` 的最小 runtime evidence。**

本轮完成后应做到：

1. 新增 2 个 `intentional_divergence` shadow cases：
   - `legacy_next_open_fok_insufficient_depth_divergence`
   - `legacy_next_open_limit_gtc_later_bar_cross_divergence`
2. fixed shadow suite 从 `50` 个 case 扩到 `52` 个 case
3. `intentional_divergence_verified` 从 `8` 增到 `10`
4. intentional-divergence 不再只覆盖 `price / depth / volume / zero-volume`，也开始覆盖 `order-type / TIF runtime`
5. fixed shadow 现能固定一类“summary 可能不变，但 execution contract 已发生变化”的高价值 divergence

---

## 4. 本轮范围

### 4.1 要做

1. 新增 `FOK insufficient depth` intentional-divergence case
2. 新增 `later-bar GTC limit cross` intentional-divergence case
3. 为两类 divergence 补 machine-checkable evidence checks
4. 更新 fixed shadow registry / manifest summary / reason counts / CLI tests
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩 long-short / margin / closeout runtime shadow
- 不顺手做 production runtime 接入
- 不重写 repo-local fixed-order V1 bridge 为通用 order-type simulator
- 不把这轮扩大成完整 order-type matrix（例如 `IOC` 全覆盖）

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_ORDER_TYPE_TIF_RUNTIME_PLAN_2026-04-10.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 6. 分步计划

### Step 1 - 文档落盘并锁定 blind spot

- 新建本实施文档
- 明确本轮只补 `FOK` 与 later-bar `GTC` 两类 order-type / TIF runtime blind spot
- 明确这轮要冻结的是 runtime contract，而不只是结果 summary

### Step 2 - 扩 fixed shadow cases

- 新增 2 个 intentional-divergence cases
- 保持 case 结构最小化，只引入必要的 `FOK` / later-bar `GTC` runtime 条件
- 尽量复用现有 fixed shadow runner，不为这轮预先膨胀通用 order-type framework

### Step 3 - 收口测试合同

- 更新 registry、suite manifest summary、intentional-divergence reason counts 与 coverage axis counts
- 为两个新 case 各自补 CLI-level assertions
- 必要时补“summary/curve match 但 structured facts diverge”这一类 shadow 断言

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 order-type / TIF runtime coverage
- [x] Step 2 已完成：新增 `FOK` 与 later-bar `GTC` 两个 intentional-divergence cases
- [x] Step 3 已完成：suite manifest summary、reason counts、coverage axis counts 与 CLI assertions 已同步更新到 `52 / 42 / 10`
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已验证通过，文档已回写并准备提交保存

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "fok or later_bar or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_order_type_tif_runtime
```

通过门槛：

- 新增 2 个 order-type / TIF runtime divergence case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 9. 风险与遗留项

1. 本轮即使补齐 `FOK` 与 later-bar `GTC`，也不代表完整 order-type / TIF matrix 已结束
2. 如果这轮不需要新增 bridge helper，只能说明现有 fixed shadow runner 已足以承载这两类 runtime divergence，不代表 repo-local bridge 已演化为通用 execution simulator
3. fixed shadow 仍只是 fixed evidence，不是 production runtime coverage

---

## 10. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `52` / `42` / `10`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_fok_insufficient_depth_divergence`、`legacy_next_open_limit_gtc_later_bar_cross_divergence`
- 是否补了 bridge helper：否；本轮未再新增 repo-local fixed-order V1 bridge helper，现有 fixed shadow runner 已足以冻结 order-type / TIF runtime divergence
- suite summary 实际更新为：`case_count = 52`、`expected_parity_verified = 42`、`intentional_divergence_verified = 10`
- 实际验证结果：`python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "fok or later_bar or registry_is_stable or summarizes_coverage_contract"` -> `4 passed, 58 deselected, 124 warnings`；`python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `62 passed, 124 warnings`；`python -m pytest projects/engine_v2/tests -q` -> `224 passed, 448 warnings`；`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.16s`；`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_order_type_tif_runtime` -> 全 52 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：`FOK` insufficient-depth case 现能在 `summary/curve` 保持 match 时，仍固定 `fok_expired` / `time_in_force=fok` / `max_fillable_quantity=4.0` 的结构化 runtime divergence；later-bar `GTC` limit-cross case 现能固定 `2024-01-04` later-bar fill、`is_resting_order=True`、`execution_attempt_count=2` 与 `price=9.5` 的 resting-order runtime 证据
- 下一步建议：fixed shadow 后续应优先转向更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 blind spot，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合
