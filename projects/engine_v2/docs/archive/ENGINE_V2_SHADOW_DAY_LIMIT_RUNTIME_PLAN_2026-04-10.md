# Engine V2 shadow DAY limit runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 `DAY` limit runtime blind spot，优先冻结 buy/sell 两侧的 single-bar limit-expiry contract，避免 replace-gate 已覆盖 `IOC / FOK / GTC` 后，仍漏掉最基础的 `DAY` “只看首个 execution bar，未过价即当日失效” 行为差异

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_IOC_RUNTIME_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 54`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 12`

当前 fixed shadow 已开始覆盖 order-type / TIF runtime：

- buy/sell `IOC` immediate expiry
- `FOK` insufficient depth
- later-bar `GTC` limit cross

但这条线仍缺一块基础边界：

- **buy/sell `DAY` limit not-marketable 还没有 fixed shadow evidence**

这意味着 replace-gate 现在已经能回答：

- `IOC` 是否只看首个 execution bar 并立刻取消
- `FOK` 是否会整单 kill
- `GTC` 是否会跨 bar 存活

却还不能稳定回答：

- 普通 `DAY` limit 是否真的只看首个 execution bar
- 当 next-open ask/bid 没有过价时，V2 是否会稳定输出 `limit_not_reached`
- 当 repo-local V1 fixed bridge 仍沿 legacy `open` 路径成交时，这种分叉是否已被固定成 intentional divergence

---

## 2. 为什么这轮优先做它

这轮继续补 `DAY` limit，收益仍然很高，因为：

1. `DAY` 是最基础的 limit contract；如果它没有 fixed evidence，那么当前 order-type / TIF coverage 仍不是最小闭环
2. `DAY` 与上一轮 `IOC` 正好互补：
   - `IOC` 证明“未成交部分立即取消”
   - `DAY` 证明“只在首个 execution bar 判断 marketability，未过价则直接 `limit_not_reached`”
3. `DAY` 的差异同样可能是 **structured-fact-only divergence**：
   - V1 repo-local fixed bridge 仍可能按 legacy `open` 路径成交
   - V2 则会按 ask/bid side-specific reference price 判断并输出 `limit_not_reached`
   - 在最小切片里，`summary/curve` 仍可能保持 match，但 execution contract 已经分叉

换句话说，如果 fixed shadow 还不把 `DAY` limit 也冻住，那么当前 replace-gate 仍不能说：

- “最核心的 `DAY / IOC / FOK / GTC` order-type runtime 已都有最小 fixed evidence”

---

## 3. 目标

**把 fixed shadow 再扩 2 个 `DAY` limit intentional-divergence cases，补齐 buy/sell 两侧的最小 runtime evidence。**

本轮完成后应做到：

1. 新增 2 个 `intentional_divergence` shadow cases：
   - `legacy_next_open_limit_day_buy_not_marketable_divergence`
   - `legacy_next_open_limit_day_sell_not_marketable_divergence`
2. fixed shadow suite 从 `54` 个 case 扩到 `56` 个 case
3. `intentional_divergence_verified` 从 `12` 增到 `14`
4. intentional-divergence 不再只覆盖 `IOC / FOK / GTC` order-type runtime，也开始覆盖 `DAY` limit expiry
5. replace-gate 现能冻结 buy/sell 两侧 “legacy open-price 会成交，但 V2 side-specific price 会 `limit_not_reached`” 的结构化证据

---

## 4. 本轮范围

### 4.1 要做

1. 新增 buy-side `DAY` limit-not-marketable intentional-divergence case
2. 新增 sell-side `DAY` limit-not-marketable intentional-divergence case
3. 为两类 divergence 补 machine-checkable evidence checks
4. 更新 fixed shadow registry / manifest summary / reason counts / coverage axis counts / CLI tests
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩完整 `DAY` limit matrix（例如 partial fill / no-volume / cash-limit 全覆盖）
- 不顺手扩到 short / margin / locate runtime
- 不重写 repo-local fixed-order V1 bridge 为更通用的 order simulator

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_DAY_LIMIT_RUNTIME_PLAN_2026-04-10.md`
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
- 明确本轮只补 buy/sell 两侧 `DAY` limit-not-marketable blind spot
- 明确这轮要冻结的是 `DAY` single-bar limit-expiry contract，而不只是净值结果

### Step 2 - 扩 fixed shadow cases

- 新增 2 个 `DAY` limit intentional-divergence cases
- buy case 重点冻结 `ask_price` 驱动的 `limit_not_reached`
- sell case 重点冻结 `bid_price` 驱动的 `limit_not_reached`
- 让 case 尽量保持 “`summary/curve` 可不漂，但 runtime contract 已分叉” 的最小切片

### Step 3 - 收口测试合同

- 更新 registry、suite manifest summary、intentional-divergence reason counts 与 coverage axis counts
- 为两个新 case 各自补 CLI-level assertions
- 必要时固定 `summary/curve match + fills/rejections intentional divergence` 这一类 shadow 断言

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 `DAY` limit side-specific runtime coverage
- [x] Step 2 已完成：新增 buy/sell 两个 `DAY` limit intentional-divergence cases
- [x] Step 3 已完成：suite manifest summary、reason counts、coverage axis counts 与 CLI assertions 已同步更新到 `56 / 42 / 14`
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已验证通过，文档已回写并准备提交保存

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "day_ or limit_day or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_day_limit_runtime
```

通过门槛：

- 新增 2 个 `DAY` limit runtime divergence case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 9. 风险与遗留项

1. 本轮即使补齐 buy/sell `DAY` limit，也不代表完整 `DAY` matrix 已结束
2. 如果本轮不需要新增 bridge helper，只能说明现有 fixed shadow runner 足以承载这两类 `DAY` divergence，不代表 repo-local bridge 已演化为通用 execution simulator
3. fixed shadow 仍只是 fixed evidence，不是 production runtime coverage

---

## 10. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `56` / `42` / `14`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：
  - `legacy_next_open_limit_day_buy_not_marketable_divergence`
  - `legacy_next_open_limit_day_sell_not_marketable_divergence`
- 是否补了 bridge helper：
  - 没有；本轮只修正了 sell-side `DAY` case 的 execution bar `bid_price` 位点，让 fixed shadow fixture 与 next-open `DAY` runtime contract 对齐
- suite summary 实际更新为：
  - `case_count = 56`
  - `expected_parity_verified = 42`
  - `intentional_divergence_verified = 14`
  - `intentional_divergence_reason_counts.day_buy_limit_not_marketable = 1`
  - `intentional_divergence_reason_counts.day_sell_limit_not_marketable = 1`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "day_ or limit_day or registry_is_stable or summarizes_coverage_contract"` -> `7 passed, 59 deselected, 132 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `66 passed, 132 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `228 passed, 456 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.14s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_day_limit_runtime` -> 全 56 个 case `unexpected_diffs=0`
- 关键冻结结果：
  - buy-side `DAY` case 现稳定冻结 `rejections[0].reason_code = limit_not_reached`
  - buy-side `DAY` case 现稳定冻结 `reference_price_source = ask_price` 与 `observed_price = 10.5`
  - sell-side `DAY` case 现稳定冻结 `rejections[0].reason_code = limit_not_reached`
  - sell-side `DAY` case 现稳定冻结 `reference_price_source = bid_price` 与 `observed_price = 9.5`
  - 两个 case 都显式证明：即使 `summary/curve` 仍 match，legacy `open` fill path 与 V2 side-specific `DAY` marketability contract 也可能已经分叉
- 下一步建议：
  - 继续保持 `Phase 4` deferred
  - fixed shadow 如继续扩充，应优先转向更一般 runtime / portfolio surface，而不是回到已相对密集的 terminal target-resolution 组合
