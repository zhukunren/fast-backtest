# Engine V2 shadow IOC runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 `IOC` immediate-or-cancel runtime blind spot，优先冻结 buy/sell 两侧的 side-specific reference-price expiry contract，避免 replace-gate 只知道 `FOK` / later-bar `GTC` 已分叉，却仍漏掉 `IOC` “只看首个 execution bar + 立即取消残余”的核心行为差异

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ORDER_TYPE_TIF_RUNTIME_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 52`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 10`

当前 intentional-divergence 已经不再只覆盖：

- `price / depth / volume / rejection`

也开始覆盖：

- `FOK` insufficient depth
- later-bar `GTC` limit cross

但 order-type / TIF runtime contract 仍有一个明显空洞：

- **`IOC` immediate-or-cancel 还没有 fixed shadow evidence**

这会导致 replace-gate 目前只能回答：

- `FOK` 是否会整单 kill
- `GTC` 是否会跨 bar 持续存活

却还不能稳定回答：

- `IOC` 是否真的只看首个 execution bar
- `IOC` 的 marketability 判断是否真的按 **buy 看 ask / sell 看 bid**
- 当 legacy open-price 路径与 V2 side-specific reference-price 路径分叉时，差异是否已经被固定成 intentional divergence

---

## 2. 为什么这轮优先做它

这轮继续补 `IOC`，收益仍然很高，因为：

1. `IOC` 已在 V2 execution policy 中有明确合同与测试，但 fixed shadow 还没有任何对应证据
2. `IOC` 与上一轮 `FOK` / `GTC` 正好形成互补：
   - `FOK` 证明“必须整单成交，否则 kill”
   - `GTC` 证明“未成交时允许跨 bar 存活”
   - `IOC` 证明“只看首个 execution bar，未成交部分立即取消”
3. `IOC` 的差异同样可能是 **structured-fact-only divergence**：
   - V1 repo-local fixed bridge 仍可能按 legacy `open` 路径成交
   - V2 则会按 `ask_price` / `bid_price` 判断是否过价并输出 `ioc_expired`
   - 在某些切片里，`summary/curve` 仍可能保持 match，但 execution contract 已经分叉

换句话说，如果 fixed shadow 不把 `IOC` 也冻住，那么当前 replace-gate 仍缺一块关键边界：

- “order-type / TIF runtime 已开始覆盖”

还不等于：

- “`DAY / IOC / FOK / GTC` 的核心差异都已有最小 fixed evidence”

---

## 3. 目标

**把 fixed shadow 再扩 2 个 `IOC` intentional-divergence cases，补齐 buy/sell 两侧的最小 runtime evidence。**

本轮完成后应做到：

1. 新增 2 个 `intentional_divergence` shadow cases：
   - `legacy_next_open_limit_ioc_buy_not_marketable_divergence`
   - `legacy_next_open_limit_ioc_sell_not_marketable_divergence`
2. fixed shadow suite 从 `52` 个 case 扩到 `54` 个 case
3. `intentional_divergence_verified` 从 `10` 增到 `12`
4. intentional-divergence 不再只覆盖 `FOK` / `GTC` 的 order-type runtime，也开始覆盖 `IOC`
5. replace-gate 现能冻结 buy/sell 两侧 “legacy open-price 会成交，但 V2 side-specific price 会 `ioc_expired`” 的结构化证据

---

## 4. 本轮范围

### 4.1 要做

1. 新增 buy-side `IOC` limit-not-marketable intentional-divergence case
2. 新增 sell-side `IOC` limit-not-marketable intentional-divergence case
3. 为两类 divergence 补 machine-checkable evidence checks
4. 更新 fixed shadow registry / manifest summary / reason counts / coverage axis counts / CLI tests
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩完整 `IOC` matrix（例如 cash-limit partial fill / volume-cap partial fill 全覆盖）
- 不顺手把 shadow 扩到 short / margin / locate runtime
- 不重写 repo-local fixed-order V1 bridge 为更通用的 order simulator

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_IOC_RUNTIME_PLAN_2026-04-10.md`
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
- 明确本轮只补 buy/sell 两侧 `IOC` limit-not-marketable blind spot
- 明确这轮要冻结的是 `IOC` 的 side-specific marketability contract，而不只是结果净值

### Step 2 - 扩 fixed shadow cases

- 新增 2 个 `IOC` intentional-divergence cases
- buy case 重点冻结 `ask_price` 驱动的 `ioc_expired`
- sell case 重点冻结 `bid_price` 驱动的 `ioc_expired`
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

- [x] Step 1 已完成：本轮 blind spot 已定义为 `IOC` side-specific runtime coverage
- [x] Step 2 已完成：新增 buy/sell 两个 `IOC` intentional-divergence cases
- [x] Step 3 已完成：suite manifest summary、reason counts、coverage axis counts 与 CLI assertions 已同步更新到 `54 / 42 / 12`
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已验证通过，文档已回写并准备提交保存

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "ioc or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_ioc_runtime
```

通过门槛：

- 新增 2 个 `IOC` runtime divergence case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 9. 风险与遗留项

1. 本轮即使补齐 buy/sell `IOC`，也不代表完整 `IOC` matrix 已结束
2. 如果本轮不需要新增 bridge helper，只能说明现有 fixed shadow runner 足以承载这两类 `IOC` divergence，不代表 repo-local bridge 已演化为通用 execution simulator
3. fixed shadow 仍只是 fixed evidence，不是 production runtime coverage

---

## 10. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `54` / `42` / `12`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_limit_ioc_buy_not_marketable_divergence`、`legacy_next_open_limit_ioc_sell_not_marketable_divergence`
- 是否补了 bridge helper：否；本轮未再新增 repo-local fixed-order V1 bridge helper，现有 fixed shadow runner 已足以冻结 buy/sell 两侧 `IOC` side-specific marketability divergence
- suite summary 实际更新为：`case_count = 54`、`expected_parity_verified = 42`、`intentional_divergence_verified = 12`
- 实际验证结果：`python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "ioc or registry_is_stable or summarizes_coverage_contract"` -> `4 passed, 60 deselected, 128 warnings`；`python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `64 passed, 128 warnings`；`python -m pytest projects/engine_v2/tests -q` -> `226 passed, 452 warnings`；`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.14s`；`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_ioc_runtime` -> 全 54 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：buy-side `IOC` case 现能固定 `ioc_expired`、`reference_price_source=ask_price` 与 `observed_price=10.5`，并显式证明 legacy open-price fill path 会与 ask-side marketability contract 分叉；sell-side `IOC` case 现能固定 `ioc_expired`、`reference_price_source=bid_price` 与 `observed_price=9.5`，并显式证明 legacy open-price exit path 会与 bid-side marketability contract 分叉
- 下一步建议：fixed shadow 后续如继续沿 order-type / TIF runtime 深挖，可只在真实 blind spot 明确时再补更完整 `IOC` matrix；更高收益的主线则应逐步转向更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap
