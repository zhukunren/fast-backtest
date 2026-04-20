# Engine V2 Shadow Next High-ROI Blind Spot Selection Plan

**文档状态**: completed
**创建日期**: 2026-04-20
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（进入下一轮主线前的排序与选线）

---

## 1. 背景

截至当前：

- fixed shadow suite 已到 `112` 个 case
- `expected_parity = 52`
- `intentional_divergence = 60`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

并且最新一轮已经完成：

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_LIMIT_MARKETABILITY_CLOSURE_PLAN_2026-04-20.md`

这意味着：

- exact-order side-specific limit-marketability 已从 representative pair 推进到 `IOC / DAY x buy / sell` 最小闭环
- exact-order execution/runtime supporting line 已不再明显缺单标 order-intent / marketability / price-path / open-only liquidity 的局部象限

因此，进入下一轮主线前，不能再按“哪里还能再补两个 execution case”来选线；必须回到 **replace-gate 现在真正还缺什么** 来排序。

---

## 2. 本轮排序准则

下一条主线的优先级，按下面四条判断：

1. 是否直接提升 replace-gate 判断力，而不是只增加 case 数量
2. 是否覆盖更一般的 runtime / portfolio blind spot，而不是继续机械补单标 execution 局部矩阵
3. 是否仍留在 `Phase 3` supporting line 内，不重开 `Phase 4`
4. 是否能复用现有 V2 shadow harness 与既有证据，而不是把范围扩到主项目接入或生产 IO

---

## 3. 候选 blind spot 排序

### 3.1 第 1 名：cash-runtime divergence / convergence contract closure

**结论**: 这是下一轮主线，收益最高。

原因：

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md` 已明确写出：当前更高收益的顺序，不是立刻推广 `ledger.cash` 为 suite-wide parity，而是先冻结最小 cash-runtime divergence / convergence 路径
2. 这条线直接关系到 replace-gate 能否从“知道有 cash blind spot”推进到“知道哪些 cash row 应该分叉、哪些 row 应该收敛”
3. 它覆盖的是更一般的 portfolio runtime，而不是再补一个单标 execution 局部样本
4. 它不需要重开 `Phase 4`，也不需要引入 margin / short / house-rule 组合状态空间

当前边界为什么还不够：

- 现在 suite 已经有大量 cash-runtime 证据，但它们仍更像“多条已知 blind spot 的集合”
- replace-gate 还缺一条更清晰的合同边界：  
  - 哪些 ledger row 的 `cash / pending_proceeds / buying_power` 分叉是 intentional divergence  
  - 哪些 later settlement row 的重新并回是 convergence  
  - 哪些相邻 benign surface 不该被误提升成伪 diff

所以更高 ROI 的下一步不是“再补一个 execution 象限”，而是把 **cash-runtime blind spot -> cash-runtime contract surface** 推进一步。

### 3.2 第 2 名：exact-order generic multi-order cash/runtime closure

**结论**: 值得做，但优先级低于 cash-runtime contract closure。

原因：

- 当前 exact-order supporting line 已覆盖：
  - funding-source runtime
  - settlement-runtime
  - mixed-source reentry
  - run-end carry
  - benign parity surface
  - rank-competition parity
  - order-intent / marketability / price-path / liquidity runtime
- 但 generic same-day multi-order cash/runtime 在 exact-order bridge 下还没有形成一条同等级的 closure 叙事

为什么不是第 1 名：

- 它仍然更偏“exact-order bridge 继续补 portfolio blind spot”
- 而当前 replace-gate 最明确、最直接阻塞判断升级的，是 cash-runtime contract 仍未被正式收口

所以它应作为 **cash-runtime contract closure 之后的次优先 mainline**，而不是当前轮次。

### 3.3 第 3 名：直接把 `ledger.cash` 提升为 suite-wide expected-parity contract

**结论**: 当前不应作为主线。

原因：

1. assessment 已明确反对现在就这样做
2. 多条 current parity slice 会在中间 ledger rows 上分叉，后续又可能在 settlement 日重新 convergence
3. 如果现在就把 `ledger.cash` 全局提升成 parity contract，会把当前已知 intentional divergence 错误地重分类成 bug

它不是“高 ROI 主线”，而是 **在 cash-runtime contract closure 之后才有资格讨论的后续动作**。

### 3.4 第 4 名：重开 `Phase 4` forced-closeout / house-rule 组合

**结论**: 继续 deferred。

原因：

- 当前没有新的 shadow diff 迫使重开
- 状态空间扩大太快
- 成本高于当前 replace-gate 增益

这条线仍保持：

- 只在真实 shadow diff 或明确业务需求出现时再开启

---

## 4. 本轮选线结论

下一轮主线，选：

**cash-runtime divergence / convergence contract closure**

更准确地说：

- 不再机械补 execution matrix
- 不急着全局推广 `ledger.cash` parity
- 先把现有 cash-runtime evidence 收口成一条更清晰的最小合同边界

---

## 5. 进入下一轮主线前的约束

下一轮如果开始实施，应继续遵守：

1. 先新建专门实施文档
2. 只围绕 cash-runtime contract closure 收范围
3. 不顺手重开 `Phase 4`
4. 不处理非 V2 文件
5. 完成后单独提交，再进入再下一轮主线

---

## 6. 本轮产出

本轮只完成两件事：

1. 对 post-112-case 的候选 blind spot 做排序
2. 选定下一轮主线为 `cash-runtime divergence / convergence contract closure`

本轮不改 V2 代码，不扩 case，不改运行时实现。
