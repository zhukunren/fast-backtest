# Engine V2 下一步推进顺序计划

**文档状态**: historical planning note
**创建日期**: 2026-04-08
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 统一记录 priority provenance 主线完成后的下一步推荐顺序

---

## 1. 背景

截至 `priority provenance / multi-leaf queue priority` 这一轮完成后，V2 已经把：

- replacement lineage 的 active-leaf-only control 语义冻结；
- replacement leaf / modify leaf 的 queue priority provenance 显式落到 execution metadata、replay 与 `broker_report`；
- baseline 扩展到 49 个 case。

但“下一步候选”如果直接按“multi-leaf residual -> 更细 payload -> forced-closeout 组合”推进，仍有一个顺序问题：

- 当前 execution / control-order 还有 correctness hardening 缺口；
- 如果不先补这些基础 contract，就会把原本属于 correctness 的噪声带进 residual 语义和后续 shadow diff；
- “主项目最小化接入”也必须严格收缩成 CLI `v2_shadow`，不能提前演变成 `app/ / web/ / ai/` 主链接入。

因此需要先把“候选事项列表”整理成一份更严格的推进顺序文档。

---

## 2. 目标

本文件只回答一件事：

- 在当前 V2 能力基础上，下一轮到后续几轮主线，最合理的推进顺序是什么。

本文件不代表这些主线已经开始实施；它只定义顺序、门槛和非目标。

---

## 3. 本轮范围

### 3.1 要做

1. 明确把 `P0 control-order correctness hardening` 提到所有新语义扩展之前
2. 明确 `multi-leaf residual quantity policy` 仍是第一条功能主线
3. 明确“主项目最小化接入”只允许定义成 CLI `v2_shadow`
4. 明确 `broker_report / orderbook payload` 走 diff-driven 增量，而不是独立膨胀
5. 明确 `forced-closeout / house-rule` 组合继续延后

### 3.2 不做

本轮明确不做：

- 不启动新的 execution / analytics 主线实现
- 不把 V2 接入 `app/ / web/ / ai/` 主链
- 不新增默认引擎切换
- 不为了“统一规划”再拆新的长期路线图

---

## 4. 顺序总览

推荐顺序固定为：

1. `Phase 0` - `P0 control-order correctness hardening`
2. `Phase 1` - `multi-leaf residual quantity policy`
3. `Phase 2` - CLI-only `v2_shadow` 最小接入
4. `Phase 3` - diff-driven `broker_report / orderbook payload`
5. `Phase 4` - 更复杂的 `forced-closeout / house-rule` 组合（延后）

---

## 5. 各阶段定义

### Phase 0 - P0 control-order correctness hardening

**目标**

- 先补 execution/control-order 的基础合同，让后续 residual / shadow diff 建立在更干净的语义上。

**范围**

- truly invalid / incompatible `cancel/replace/modify target` 不再 silent no-op，必须显式输出 rejection
- stale lineage target 继续保持 intentional ignore，不回退已经冻结的 active-leaf-only 语义
- `cancel/replace/modify` 统一冻结 target compatibility 守卫，至少覆盖 `symbol` / `side`
- `modify_acknowledged` 只在 target 仍是有效 pending GTC 时输出
- long-only / long-short simulator 保持同一 contract

**不做**

- 不在这一步扩 orderbook payload
- 不在这一步扩 forced-closeout 组合
- 不在这一步做 shadow 接入

**完成门槛**

- targeted regression 覆盖 invalid target / mismatched target / stale modify ack 三类场景
- stale ancestor / stale competing replacement target ignore 语义无回归
- `projects/engine_v2/tests/test_execution_policy.py`
- `projects/engine_v2/tests/test_v1_v2_baselines.py`
- `projects/engine_v2/tests -q`

### Phase 1 - multi-leaf residual quantity policy

**目标**

- 把刚冻结的 lineage priority provenance 延伸到 residual quantity 归属规则。

**范围**

- 冻结 multi-leaf lineage 在 partial fill / replace / modify / cancel 后的 remaining quantity 所属关系
- 冻结 active leaf、inactive leaf 与 residual consumption 的行为边界
- baseline 新增 multi-leaf residual slice

**不做**

- 不顺手开启 forced-closeout 新主线
- 不顺手扩主项目入口

**完成门槛**

- 新增 baseline / regression 后，无 unexplained 旧 case 回归
- residual 行为可被 replay / broker report 最小解释

### Phase 2 - CLI-only `v2_shadow` 最小接入

**目标**

- 开始替换窗口所需的最小并行消费能力，但仅限 CLI shadow，不触碰默认主链。

**范围**

- 新增 CLI 可用的 `v2_shadow` 入口
- 同一输入由 V1 产正式结果，由 V2 做 shadow run
- 对 orders / fills / rejections / ledger / curve 做最小差异落盘
- 保留单开关回退到 V1
- 当前阶段所有实现物仍限定在 `projects/engine_v2/` 内，不触碰主项目默认入口

**不做**

- 不接入 Web
- 不接入 AI
- 不设为默认引擎
- adapter 不承担领域语义

**完成门槛**

- 固定切片可稳定生成 V1 正式结果 + V2 shadow 结果
- 差异能被按类别记录和归因
- 回退是配置切换，不是代码回滚

### Phase 3 - diff-driven `broker_report / orderbook payload`

**目标**

- 只在 shadow diff 或 residual 解释确实不够时，补最小必需的可见性字段。

**范围**

- 按 diff 归因缺口补 `broker_report` / `execution_replay` / orderbook payload
- 新字段必须直接服务于 residual / queue / closeout 的解释

**不做**

- 不做独立的“报表做厚”主线
- 不以 payload 扩张代替语义冻结

**完成门槛**

- 每个新增字段都能对应一个已知 diff / 诊断盲区
- 文档与测试能解释“为什么需要这个字段”

### Phase 4 - 更复杂的 `forced-closeout / house-rule` 组合

**目标**

- 仅在真实 shadow diff 或明确业务需求出现时，再继续扩大 forced-closeout / house-rule 状态空间。

**当前结论**

- 这条线继续保留为延后项；
- 当前不适合作为下一轮主线；
- 只有在前 3 阶段已经给出明确触发证据时才重开。

---

## 6. 为什么这样排序

1. correctness 优先级高于新语义扩展  
   如果 truly invalid control target、cancel target compatibility、modify ack 时机这类问题还未硬化，后续 residual / shadow diff 会混入本不该存在的噪声；但 stale lineage target ignore 语义本身已经冻结，不应在这一步被误伤。

2. residual 是 priority provenance 的自然下一跳  
   现在已经能回答“为什么是这条 leaf 拥有 queue priority”，下一步最自然就是回答“为什么剩余数量属于这条 leaf”。

3. 接入必须晚于 correctness / residual  
   如果过早接 shadow，很多 diff 只是在暴露已知 contract 缺口，而不是在验证新语义。

4. payload 应由 diff 反推，而不是先行膨胀  
   更细字段应该服务于解释，而不是先把 report 做厚再寻找用途。

5. forced-closeout 组合最容易放大状态空间  
   因此应等真实触发证据出现后再重开。

---

## 7. 验证建议

仅文档更新时：

```powershell
python -m pytest tests/test_documentation_contracts.py -q
```

后续真正实施各阶段时，至少应补：

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
```

如进入 `v2_shadow` 阶段，再追加固定切片对照命令。

---

## 8. 风险与约束

1. `主项目最小化接入` 必须严格解释为 CLI `v2_shadow`，且当前阶段实现物应留在 `projects/engine_v2/` 内，不能在文义或代码边界上滑向 Web/AI/default cutover
2. 文档里出现的“下一步候选”不再等于“下一轮直接开工项”，仍要先过 correctness gate
3. 任何后续新主线都仍需先落实施文档，再编码推进

---

## 9. 完成状态

- [x] 已把原始候选事项重排为更严格的推进顺序
- [x] 已明确 `v2_shadow` 是唯一允许插入的“最小化接入”形态
- [x] 已明确 `broker_report / orderbook payload` 走 diff-driven 增量
- [x] 已明确 `forced-closeout / house-rule` 继续延后

---

## 10. 阶段进度快照

- [x] `Phase 0` 已按 `projects/engine_v2/docs/ENGINE_V2_CONTROL_ORDER_CORRECTNESS_PLAN_2026-04-08.md` 完成：truly invalid / incompatible target 显式 rejection，stale lineage target 继续 intentional ignore，baseline 增至 51 个 case
- [x] `Phase 1` 已按 `projects/engine_v2/docs/ENGINE_V2_RESIDUAL_QUANTITY_POLICY_PLAN_2026-04-08.md` 完成：replace / modify quantity 统一到 lineage-total 口径，control terminal residual 与 replay / `broker_report` explanation 字段同步对齐，baseline 增至 53 个 case
- [x] `Phase 2` 已按 `projects/engine_v2/docs/ENGINE_V2_CLI_SHADOW_PLAN_2026-04-08.md` 完成：repo-local fixed cases、`v1 | v2_shadow | v2` selector、`case_manifest.json` / `v1_result.json` / `v2_result.json` / `shadow_diff.json` artifact，以及 `not_yet_supported` diff 分类显式落盘
- [x] `Phase 3` 已按 `projects/engine_v2/docs/ENGINE_V2_DIFF_DRIVEN_PAYLOAD_PLAN_2026-04-08.md` 完成：`execution_replay` 已补 queue / residual / orderbook / closeout 最小解释字段，`broker_report` / `execution_replay` 共享 payload 已收口，且 `v2_result.json` 已稳定落 `execution_replay` / `broker_report`
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_MULTI_SYMBOL_PROCEEDS_PLAN_2026-04-08.md` 完成：fixed shadow suite 已从 11 个 case 扩到 12 个，并新增 1 个 minimal multi-symbol same-day proceeds parity slice；这补的是 replace-gate blind spot，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_BLINDSPOTS_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 12 个 case 扩到 14 个，并继续补上 same-day multi-order cash-chain partial-fill parity 与 multi-symbol rank-competition parity 两个 portfolio blind spot；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_GUARDRAILS_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 14 个 case 扩到 16 个，并继续补上 shared bar liquidity queue parity 与 sell-side position-limit partial-fill parity 两个 execution-guardrail blind spot；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_ORDER_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 16 个 case 扩到 18 个，并继续补上 GTC resting-priority queue parity 与 replacement-leaf priority-reset parity 两个 control-order blind spot；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_EVENT_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 18 个 case 扩到 20 个，并继续补上 GTC cancel-acknowledged parity 与 GTC modify-in-place parity 两个 control-event blind spot，`shadow_diff` 现也开始冻结最小 `events` section；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 20 个 case 扩到 22 个，并继续补上 same-day `replace -> cancel(new leaf)` parity 与 multi-revision `modify -> cancel` parity 两个 control-runtime blind spot；repo-local fixed-order V1 bridge 的 same-day control timing 现已修正为先当日 attempt、后同日 control sequence，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_STALE_LINEAGE_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 22 个 case 扩到 24 个，并继续补上 stale ancestor `cancel` ignored parity 与 competing stale `replace` ignored parity 两个 stale-lineage blind spot；repo-local fixed-order V1 bridge 现已补最小 lineage-root / active-leaf helper 来区分 stale-lineage ignore 与 truly inactive target，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LINEAGE_RUNTIME_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 24 个 case 扩到 26 个，并继续补上 stale ancestor `modify` ignored parity 与 multi-replace lineage chain parity 两个 lineage-runtime blind spot；repo-local fixed shadow 现已能把 stale modify ignore 与两步 replacement lineage continuation 一起冻结成 fixed parity evidence，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_RUNTIME_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 26 个 case 扩到 28 个，并继续补上 same-day `modify -> replace` crossover parity 与 `replace -> modify(active leaf)` residual parity 两个 mixed-lineage blind spot；repo-local fixed shadow 现已能把 mixed replace+modify runtime 也冻结成 fixed parity evidence，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_CANCEL_RUNTIME_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 28 个 case 扩到 30 个，并继续补上 same-day `modify -> replace -> cancel(new leaf)` parity 与 `replace -> modify(active leaf) -> cancel` residual parity 两个 mixed cancel-runtime blind spot；repo-local fixed shadow 这轮未再新增 lineage helper，说明现有 active-leaf / lineage-total residual 合同已足以承载 mixed cancel terminal branch，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_POST_CANCEL_TARGET_RESOLUTION_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 30 个 case 扩到 32 个，并继续补上 `replace -> cancel` 后 stale root inactive-target rejection parity，与 `replace -> modify -> cancel` 后 inactive leaf control rejection parity 两个 post-cancel target-resolution blind spot；repo-local fixed shadow 这轮只补了最小 invalid-control rejection helper，使 terminal lineage 后的 control request 不再在 V1 bridge 中退化为 ValueError，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_BOUNDARY_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 32 个 case 扩到 34 个，并继续补上 `replace -> cancel` 后 stale root `replace` rejection parity，与 `replace -> modify -> cancel` 后 inactive leaf `replace` rejection parity 两个 terminal target-boundary blind spot；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有 inactive-target rejection helper 已足以跨 `cancel / modify / replace` action 复用，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_PRECEDENCE_PLAN_2026-04-09.md` 完成：fixed shadow suite 已从 34 个 case 扩到 36 个，并继续补上 post-cancel `incompatible_target` 优先于 `inactive_target` 的 stale-root wrong-side `replace` parity，以及 post-cancel `future_target` 优先于 `inactive_target` 的 future-order `cancel` parity 两个 terminal target-precedence blind spot；repo-local fixed shadow 这轮补了最小 target classification helper，使 `future / incompatible / inactive` 的分流顺序与当前 V2 simulator 合同对齐，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_KIND_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 36 个 case 扩到 38 个，并继续补上 post-cancel `missing_target` 与 `unsupported_target` 的 cancel-rejected parity 两个 terminal target-kind blind spot；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有最小 target classification helper 已足以把 terminal target kind coverage 收口成闭环证据，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_CROSSOVER_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 38 个 case 扩到 40 个，并继续补上 post-cancel `unsupported_target > future_target` 的 future-unsupported `cancel` parity，以及 `future_target > incompatible_target` 的 future-incompatible `replace` parity 两个 terminal crossover blind spot；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有最小 target classification helper 已足以把 target-resolution precedence 从单点 kind 推进到 crossover 证据，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_MULTIBRANCH_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 40 个 case 扩到 42 个，并继续补上 post-cancel `unsupported_target > future_target > incompatible_target` 的 future-unsupported-incompatible `replace` parity，以及 modify-action `future_target > incompatible_target` 的 future-incompatible `modify` parity 两个 terminal multi-branch blind spot；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有最小 target classification helper 已足以把 target-resolution precedence 从两两 crossover 推进到三段式 multi-branch + action crossover 证据，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 42 个 case 扩到 44 个，并继续补上 post-cancel `missing_target` on `replace` 的 missing-target `replace` parity，以及 post-cancel `unsupported_target` on `modify` 的 unsupported-target `modify` parity 两个 terminal action-matrix blind spot；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有最小 target classification helper 已足以把 terminal pure target-kind coverage 从 `cancel`-only 推进到更完整的 action-matrix 证据，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_CLOSURE_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 44 个 case 扩到 46 个，并继续补上 post-cancel `missing_target` on `modify` 的 missing-target `modify` parity，以及 post-cancel `unsupported_target` on `replace` 的 unsupported-target `replace` parity 两个 terminal action-matrix closure blind spot；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有最小 target classification helper 已足以把 terminal pure target-kind coverage 从局部 action invariance 推进到 `cancel / replace / modify` 闭环证据，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_FUTURE_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 46 个 case 扩到 48 个，并继续补上 post-cancel `future_target` on `replace` 的 future-target `replace` parity，以及 post-cancel `future_target` on `modify` 的 future-target `modify` parity 两个 pure future-target action-matrix blind spot；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有最小 target classification helper 已足以把 pure `future_target` coverage 从 `cancel`-only 与 crossover precedence 推进到 `cancel / replace / modify` 闭环证据，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_HIGHER_ORDER_MULTIBRANCH_ACTION_MATRIX_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 48 个 case 扩到 50 个，并继续补上 post-cancel `future + unsupported + incompatible` 在 `cancel` 与 `modify` 上的两条 parity evidence；repo-local fixed shadow 这轮仍未新增 bridge helper，说明现有最小 target classification helper 已足以把更高阶 multi-branch contract 从 `replace`-only 推进到 `cancel / replace / modify` 闭环证据，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ORDER_TYPE_TIF_RUNTIME_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 50 个 case 扩到 52 个，并继续补上 `FOK` insufficient-depth divergence 与 later-bar `GTC` limit-cross divergence 两条 order-type / TIF runtime evidence；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有 fixed shadow runner 已足以冻结“`summary/curve` 可能不变但 execution runtime contract 已分叉”的结构化证据，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_IOC_RUNTIME_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 52 个 case 扩到 54 个，并继续补上 buy/sell 两侧 `IOC` limit-not-marketable divergence 两条 order-type / TIF runtime evidence；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有 fixed shadow runner 已足以冻结 legacy open-price path 与 side-specific ask/bid marketability contract 的结构化分叉，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_DAY_LIMIT_RUNTIME_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 54 个 case 扩到 56 个，并继续补上 buy/sell 两侧 `DAY` limit-not-marketable divergence 两条 order-type / TIF runtime evidence；repo-local fixed shadow 这轮未再新增 bridge helper，说明现有 fixed shadow runner 已足以冻结 single-bar `DAY` expiry 与 side-specific ask/bid marketability contract 的结构化分叉，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 56 个 case 扩到 57 个，并继续补上 run-end `pending_proceeds` carry 这一条 cash-runtime intentional-divergence evidence；replace-gate assessment 这轮也明确写清 suite-wide `ledger.cash` parity 继续 deferred，因为多条 current round-trip parity slice 仍会在 run-end proceeds carry 上分叉，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_CASH_RUNTIME_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 57 个 case 扩到 58 个，并继续补上 multi-symbol same-day proceeds rotation 在 execution parity 仍成立时的 run-end cash-state split；这轮明确把 execution parity 与 portfolio cash-runtime divergence 在同一 rotation slice 内拆开冻结，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-10.md` 完成：fixed shadow suite 已从 58 个 case 扩到 59 个，并继续补上 settlement-lag two-day carry 与 later settlement convergence 这一条 ledger-runtime intentional-divergence evidence；这轮明确把“run-end cash split”继续推进到“跨多个 ledger row 的 pending_proceeds carry + 后续 settlement 收敛”，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-11.md` 完成：fixed shadow suite 已从 59 个 case 扩到 60 个，并继续补上 multi-symbol same-day proceeds rotation 在最终 end-state 已重新收敛时的 settlement-lag ledger-runtime divergence；这轮明确把“single-symbol carry + convergence”继续推进到“portfolio-level intermediate cash split + final settlement convergence”，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-11.md` 完成：fixed shadow suite 已从 60 个 case 扩到 61 个，并继续补上 multi-symbol same-day proceeds partial-reuse slice 在 staggered settlement 过程中的 mixed `cash + pending_proceeds` runtime divergence；这轮明确把“portfolio-level pure pending carry + final convergence”继续推进到“portfolio-level mixed settled-cash + pending-proceeds split + final convergence”，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_MIXED_SOURCE_REENTRY_PLAN_2026-04-11.md` 完成：fixed shadow suite 已从 61 个 case 扩到 62 个，并继续补上 multi-symbol same-day proceeds partial-reuse slice 的 fill-time mixed-source reentry blind spot；这轮明确把“portfolio-level mixed row + final convergence”继续推进到“后续买单真实消费 `settled_cash + pending_proceeds` 的 funding-path divergence + final convergence”，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_PENDING_BUCKET_ORDER_PLAN_2026-04-11.md` 完成：fixed shadow suite 已从 62 个 case 扩到 63 个，并继续补上 multi-symbol same-day proceeds partial-reuse slice 的 stacked pending-bucket consumption-order blind spot；这轮明确把“mixed funding source 已会被后续买单消费”继续推进到“多个 pending buckets 也必须按 release-date 正确被先后消费，否则后续 settlement-day cash release timing 会分叉”，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-11.md` 完成：fixed shadow suite 已从 63 个 case 扩到 64 个，并继续补上 multi-symbol same-day proceeds partial-reuse slice 在 partial mixed-source consumption 下的 `settled_cash -> pending_proceeds` blind spot；这轮明确把“later buy 会消费 mixed funding source”继续推进到“later buy 只消费其中一部分时也必须先吃 settled cash，否则后续 funding shape 与 settlement path 都会分叉”，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_SAME_DAY_MULTI_ORDER_FUNDING_CHAIN_PLAN_2026-04-11.md` 完成：fixed shadow suite 已从 64 个 case 扩到 65 个，并继续补上 same-day multi-order funding-chain blind spot；这轮明确把“later buy 会先按正确 source precedence 改写 funding state”继续推进到“同一 execution day 上更晚的第二个 buy 也必须继承这个已改写 state，而不是退化回 aggregate buying-power 视角”，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_TOPN_FUNDING_CHAIN_PLAN_2026-04-11.md` 完成：fixed shadow suite 已从 65 个 case 扩到 66 个，并继续补上 real `TopNEqualWeightPortfolioPolicy` 生成路径上的 portfolio top_n funding-chain blind spot；这轮明确把“fixed-order second same-day buy 会继承前序 buy 改写后的 funding state”继续推进到“policy-generated 的第二笔同日 later buy 也必须继承这个已改写 state，而不是只在 `fixed_orders` harness 下成立”，且 suite-wide `ledger.cash` parity 仍继续 deferred，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_INPUT_PLAN_2026-04-12.md` 完成：fixed shadow suite 已从 66 个 case 扩到 67 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` -> shared shadow signal input 这条更接近迁移边界的 blind spot；这轮明确把“policy-generated 的第二笔同日 later buy 也必须继承前序 buy 改写后的 funding state”继续推进到“即使 raw frame 不再预写 `direction/score`，而是由 legacy `trade_function(df)` 生成输入，这条 same-day funding-chain blind spot 也必须继续稳定暴露”，且 manifest 已显式区分 `signal_input_mode` / `raw_signal_count` / `signal_count`，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PENDING_BUCKET_ORDER_PLAN_2026-04-12.md` 完成：fixed shadow suite 已从 67 个 case 扩到 68 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 same-day proceeds pending-bucket release-order blind spot；这轮明确把“legacy adapter 输入下会不会暴露单一 top_n funding-chain blind spot”继续推进到“legacy adapter 输入下 stacked pending buckets 是否仍会按 `release_date` 顺序被 later buy 正确消费”，且 manifest 继续显式区分 `signal_input_mode` / `raw_signal_count` / `signal_count`，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-12.md` 完成：fixed shadow suite 已从 68 个 case 扩到 69 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 same-day proceeds partial mixed-source settled-cash-precedence blind spot；这轮明确把“legacy adapter 输入下 stacked pending buckets 是否仍会按 `release_date` 顺序被 later buy 正确消费”继续推进到“legacy adapter 输入下 partial mixed-source buy 是否仍会先消费 `settled_cash`、再保留较新的 `pending_proceeds`”，且 manifest 继续显式区分 `signal_input_mode` / `raw_signal_count` / `signal_count`，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-12.md` 完成：fixed shadow suite 已从 69 个 case 扩到 70 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 same-day proceeds settlement-lag-runtime blind spot；这轮明确把“legacy adapter 输入下 partial mixed-source buy 是否仍会先消费 `settled_cash`、再保留较新的 `pending_proceeds`”继续推进到“legacy adapter 输入下 final sell proceeds 是否仍会跨中间 ledger rows 留在 `pending_proceeds` 并在更晚 settlement 日重新 convergence”，且 manifest 继续显式区分 `signal_input_mode` / `raw_signal_count` / `signal_count`，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-12.md` 完成：fixed shadow suite 已从 70 个 case 扩到 71 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 partial-reuse settlement-mix-runtime blind spot；这轮明确把“legacy adapter 输入下 final sell proceeds 是否仍会跨中间 ledger rows 留在 `pending_proceeds` 并在更晚 settlement 日重新 convergence”继续推进到“legacy adapter 输入下 older bucket 已 settle 成 `cash`、newer bucket 仍留在 `pending_proceeds` 时，intermediate mixed row 是否仍会稳定暴露 `cash>0 + pending_proceeds>0`”，且 manifest 继续显式区分 `signal_input_mode` / `raw_signal_count` / `signal_count`，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_MIXED_SOURCE_REENTRY_PLAN_2026-04-12.md` 完成：fixed shadow suite 已从 71 个 case 扩到 72 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 partial-reuse mixed-source reentry blind spot；这轮明确把“legacy adapter 输入下 intermediate mixed row 是否仍会稳定暴露 `cash>0 + pending_proceeds>0`”继续推进到“legacy adapter 输入下更晚 CCC buy 是否仍会真实消费 `settled_cash + pending_proceeds`、并稳定暴露组合 `buying_power`”，且 manifest 继续显式区分 `signal_input_mode` / `raw_signal_count` / `signal_count`，这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ASK_SPREAD_CASH_LIMIT_PLAN_2026-04-13.md` 完成：fixed shadow suite 已从 72 个 case 扩到 73 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol ask-spread cash-limit partial-fill blind spot；这轮明确把“legacy adapter 输入下 funding-path / settlement-path 是否仍成立”继续推进到“legacy adapter 输入下 execution-runtime ask-side reference-price drift、cash-limit partial fill 与 structured rejection 是否也仍稳定成立”，并把 single-symbol legacy trade_function case 的 V1 路由边界从 raw-frame no-op 修正为“effective signal rebuild + old single-stock bridge”，同时保留 multi-symbol legacy trade_function 的 broker bridge；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_BID_DEPTH_PLAN_2026-04-13.md` 完成：fixed shadow suite 已从 73 个 case 扩到 74 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol sell-side bid-depth VWAP round-trip blind spot；这轮明确把“legacy adapter 输入下 buy-side execution-runtime blind spot 是否成立”继续推进到“legacy adapter 输入下 sell-side bid reference / bid-depth walking / VWAP exit 是否也仍稳定成立”，并正式收口 single-symbol legacy trade_function 的 V1 bridge 语义：只重建 effective signal，不把旧单标的 `signal_close` 卖出语义整体替换成 broker `next_open` 语义；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_VOLUME_CAP_PLAN_2026-04-13.md` 完成：fixed shadow suite 已从 74 个 case 扩到 75 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol sell-side open-only volume-cap partial-exit blind spot；这轮明确把“legacy adapter 输入下 sell-side bid-depth VWAP blind spot 是否成立”继续推进到“legacy adapter 输入下 sell-side open reference / volume-cap partial exit / structured rejection 是否也仍稳定成立”，并冻结 `partial_fill_volume_cap`、`filled_quantity=5` 与 `unfilled_quantity=5` 这组 execution 证据；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_ZERO_VOLUME_PLAN_2026-04-14.md` 完成：fixed shadow suite 已从 75 个 case 扩到 76 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol sell-side zero-volume hard-rejection blind spot；这轮明确把“legacy adapter 输入下 sell-side open-only volume-cap partial-exit blind spot 是否成立”继续推进到“legacy adapter 输入下 sell-side no-fill rejection / buy-leg retention / `no_volume` structured evidence 是否也仍稳定成立”，并冻结 `reference_price_source=open`、`next_bar_trade_date=2024-01-05` 与 `lineage_remaining_quantity_before=10` 这组 execution 证据；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_BUY_VOLUME_CAP_PLAN_2026-04-14.md` 完成：fixed shadow suite 已从 76 个 case 扩到 77 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol buy-side open-only volume-cap partial-fill blind spot；这轮明确把“legacy adapter 输入下 buy-side ask-spread cash-limit blind spot 是否成立”继续推进到“legacy adapter 输入下 buy-side open reference / volume-cap partial fill / `partial_fill_volume_cap` structured rejection 是否也仍稳定成立”，并冻结 `reference_price_source=open`、`liquidity_pool=volume`、`filled_quantity=5` 与 `unfilled_quantity=5` 这组 execution 证据；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_BUY_ZERO_VOLUME_PLAN_2026-04-14.md` 完成：fixed shadow suite 已从 77 个 case 扩到 78 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol buy-side zero-volume hard-rejection blind spot；这轮明确把“legacy adapter 输入下 buy-side open-only volume-cap partial-fill blind spot 是否成立”继续推进到“legacy adapter 输入下 buy-side no-fill rejection / `no_volume` structured evidence / open-price rejection metadata 是否也仍稳定成立”，并冻结 `reference_price_source=open`、`next_bar_trade_date=2024-01-03` 与 `lineage_remaining_quantity_before=1` 这组 execution 证据；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_RUN_END_CARRY_PLAN_2026-04-14.md` 完成：fixed shadow suite 已从 78 个 case 扩到 79 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 multi-symbol same-day proceeds run-end cash split blind spot；这轮明确把“legacy adapter 输入下 single-symbol buy-side zero-volume blind spot 是否成立”继续推进到“legacy adapter 输入下更一般的 portfolio run-end `cash = 0` / `pending_proceeds > 0` / `buying_power > 0` cash split 是否也仍稳定成立”，并冻结 `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 4` 与 final BBB sell 的 `pending_proceeds_after = 1200.0` 这组 runtime 证据；这仍是 replace-gate evidence 扩充，不代表 `Phase 4` 已重开
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ORDERBOOK_PRICE_PATH_PLAN_2026-04-14.md` 完成：fixed shadow suite 已从 79 个 case 扩到 81 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 buy-side pure ask-depth VWAP hold blind spot 与 symmetric bid/ask round-trip spread blind spot；这轮明确把 adapter-generated single-symbol execution evidence 从 cash-limit / volume-cap / zero-volume / sell bid-depth 继续推进到更纯的 orderbook price-reference path，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PARITY_SURFACE_PLAN_2026-04-15.md` 完成：fixed shadow suite 已从 81 个 case 扩到 84 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol hold parity、neutral bid/ask round-trip parity 与 multi-symbol same-day proceeds round-trip parity；这轮明确把“adapter-generated blind spot 会不会稳定暴露”继续推进到“adapter-generated benign surface 会不会被 shared path 误伤”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_OPEN_ONLY_PARITY_CLOSURE_PLAN_2026-04-15.md` 完成：fixed shadow suite 已从 84 个 case 扩到 86 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol open-only round-trip parity 与 multi-symbol rank-competition round-trip parity；这轮明确把“adapter-generated parity surface 已有代表样本”继续推进到“remaining non-fixed open-only parity base case 已闭环”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ORDER_INTENT_RUNTIME_PLAN_2026-04-15.md` 完成：fixed shadow suite 已从 86 个 case 扩到 88 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 FOK insufficient-depth divergence 与 limit GTC later-bar cross divergence；这轮明确把“adapter-generated 输入只会重建 direction/score”继续推进到“adapter-generated 输入也能最小携带 order_type / time_in_force / limit_price runtime 语义”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_LIMIT_MARKETABILITY_RUNTIME_PLAN_2026-04-15.md` 完成：fixed shadow suite 已从 88 个 case 扩到 90 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 buy-side `limit + IOC` ask-side immediate-expiry divergence 与 sell-side `limit + DAY` bid-side single-bar-expiry divergence；这轮明确把“adapter-generated order-intent bridge 已能承接 FOK / resting GTC”继续推进到“adapter-generated order-intent bridge 也已具备代表性的 side-specific immediate-expiry 证据”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_MULTI_ORDER_RUNTIME_PLAN_2026-04-15.md` 完成：fixed shadow suite 已从 90 个 case 扩到 92 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 multi-order cash-chain partial-fill parity 与 same-day funding-chain divergence；这轮明确把“adapter-generated order-intent bridge 已具备 representative immediate-expiry 证据”继续推进到“adapter-generated exact-order runtime bridge 也已接通 generic multi-order portfolio/cash surface”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_FUNDING_SOURCE_RUNTIME_PLAN_2026-04-15.md` 完成：fixed shadow suite 已从 92 个 case 扩到 94 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order pending-bucket-order divergence 与 exact-order settled-cash-precedence divergence；这轮明确把“adapter-generated exact-order runtime bridge 只覆盖 same-day continuity”继续推进到“adapter-generated exact-order runtime bridge 也已覆盖更一般 multi-day funding-source blind spot”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_SETTLEMENT_RUNTIME_PLAN_2026-04-15.md` 完成：fixed shadow suite 已从 94 个 case 扩到 96 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order partial-reuse settlement-mix divergence 与 exact-order settlement-lag-runtime divergence；这轮明确把“adapter-generated exact-order runtime bridge 只覆盖 fill-time funding-source blind spot”继续推进到“adapter-generated exact-order runtime bridge 也已覆盖 downstream settlement-runtime blind spot”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_MIXED_SOURCE_REENTRY_PLAN_2026-04-15.md` 完成：fixed shadow suite 已从 96 个 case 扩到 97 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order partial-reuse mixed-source reentry divergence；这轮明确把“adapter-generated exact-order runtime bridge 已覆盖 downstream settlement-runtime blind spot”继续推进到“adapter-generated exact-order runtime bridge 也已覆盖 later mixed-source reentry consumption blind spot”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_RUN_END_CARRY_PLAN_2026-04-17.md` 完成：fixed shadow suite 已从 97 个 case 扩到 98 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order same-day proceeds run-end carry divergence；这轮明确把“adapter-generated exact-order runtime bridge 已覆盖 later mixed-source reentry consumption blind spot”继续推进到“adapter-generated exact-order runtime bridge 也已覆盖 terminal run-end carry blind spot”，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_PARITY_SURFACE_PLAN_2026-04-17.md` 完成：fixed shadow suite 已从 98 个 case 扩到 99 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order same-day proceeds round-trip parity；这轮明确把“adapter-generated exact-order runtime bridge 也已覆盖 terminal run-end carry blind spot”继续推进到“adapter-generated exact-order hint bridge 也已覆盖更贴近 blind-spot family 的 benign parity surface”，因此 supporting line 现已不再只会暴露 divergence，也开始证明 same-day proceeds benign surface 不会被 exact-order bridge 误伤，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_RANK_COMPETITION_PARITY_PLAN_2026-04-17.md` 完成：fixed shadow suite 已从 99 个 case 扩到 100 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order rank-competition round-trip parity；这轮明确把“adapter-generated exact-order hint bridge 已具备 same-day proceeds benign parity surface”继续推进到“policy-resolved candidate filtering 这条 benign surface 也已冻结”，因此 supporting line 已不只证明 selected order stream 不会漂移，也开始证明 raw frame 残留的 loser candidate rows 不会被 exact-order bridge 误泄漏回 runtime，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDER_INTENT_RUNTIME_PLAN_2026-04-17.md` 完成：fixed shadow suite 已从 100 个 case 扩到 102 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order `FOK` insufficient-depth divergence 与 exact-order limit `GTC` later-bar cross divergence；这轮明确把“adapter-generated exact-order hint bridge 只证明 `requested_quantity / requested_order_sequence` continuity”继续推进到“adapter-generated exact-order hint bridge 也开始冻结 `requested_order_type / requested_time_in_force / requested_limit_price` runtime 语义”，因此 policy-generated exact-order path 已不再只证明 selected stream continuity，也开始证明 order-intent runtime 不会在 hint bridge 上退化回默认 market/DAY，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_LIMIT_MARKETABILITY_RUNTIME_PLAN_2026-04-17.md` 完成：fixed shadow suite 已从 102 个 case 扩到 104 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order buy-side `limit + IOC` ask-side expiry divergence 与 exact-order sell-side `limit + DAY` bid-side expiry divergence；这轮明确把“adapter-generated exact-order hint bridge 已覆盖 minimum order-intent runtime fidelity”继续推进到“adapter-generated exact-order hint bridge 也已覆盖 buy/sell 两侧 side-specific limit-marketability runtime fidelity”，因此 policy-generated exact-order path 已不再只证明 keyword intent 仍在，也开始证明 ask/bid marketability branch 不会在 hint bridge 上退化回默认 open-price fill，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_PLAN_2026-04-20.md` 完成：fixed shadow suite 已从 104 个 case 扩到 106 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order ask-spread cash-limit partial-fill hold divergence 与 exact-order sell-side bid-depth VWAP round-trip divergence；这轮明确把“adapter-generated exact-order hint bridge 已覆盖 buy/sell 两侧 side-specific limit-marketability runtime fidelity”继续推进到“adapter-generated exact-order hint bridge 也已覆盖 pure orderbook price-path runtime fidelity”，因此 policy-generated exact-order path 已不再只证明 keyword intent 与 ask/bid marketability branch 仍在，也开始证明 ask-depth cash-limit partial fill 与 bid-depth VWAP execution 不会在 hint bridge 上退化回默认 open-price / shallow-price fill，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_OPEN_ONLY_LIQUIDITY_RUNTIME_PLAN_2026-04-20.md` 完成：fixed shadow suite 已从 106 个 case 扩到 108 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order zero-volume hold divergence 与 exact-order sell volume-cap round-trip parity；这轮明确把“adapter-generated exact-order hint bridge 已覆盖 pure orderbook price-path runtime fidelity”继续推进到“adapter-generated exact-order hint bridge 也覆盖 open-only liquidity-guardrail runtime surface”，因此 policy-generated exact-order path 已不再只证明 execution path 不会退化，也开始证明 remaining `no_volume` rejection blind spot 仍会稳定暴露、而相邻的 sell-side volume-cap partial-exit benign surface 不会被桥误伤成伪 diff，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_OPEN_ONLY_LIQUIDITY_CLOSURE_PLAN_2026-04-20.md` 完成：fixed shadow suite 已从 108 个 case 扩到 110 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order buy-side volume-cap hold parity 与 exact-order sell-side zero-volume round-trip divergence；这轮明确把“adapter-generated exact-order hint bridge 已覆盖 open-only liquidity-guardrail runtime surface”继续推进到“adapter-generated exact-order hint bridge 已具备最小 open-only liquidity closure”，因此 policy-generated exact-order path 已不再只证明一组代表性 pair，而是开始以 `buy volume-cap parity + buy zero-volume divergence + sell volume-cap parity + sell zero-volume divergence` 的最小闭环证明：这条桥既不会把 benign buy/sell volume-cap surface 误伤成伪 diff，也不会把 buy/sell `no_volume` hard-rejection surface 压回 legacy baseline，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_LIMIT_MARKETABILITY_CLOSURE_PLAN_2026-04-20.md` 完成：fixed shadow suite 已从 110 个 case 扩到 112 个，并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 exact-order buy-side `limit + DAY` ask-side single-bar expiry divergence 与 exact-order sell-side `limit + IOC` bid-side immediate expiry divergence；这轮明确把“exact-order side-specific limit-marketability 只覆盖 representative pair”继续推进到“exact-order side-specific limit-marketability 已具备 `IOC / DAY x buy / sell` 最小闭环”，因此 policy-generated exact-order path 已不再只证明一组 asymmetric marketability pair，而是开始以完整四象限证明 ask/bid `reference_price_source`、`observed_price` 与 immediate-vs-single-bar expiry contract 都不会在 hint bridge 上退化回 legacy open-price fill / same-bar exit，且仍不需要重开 `Phase 4`。
- [x] 基于 `projects/engine_v2/docs/ENGINE_V2_SHADOW_NEXT_HIGH_ROI_BLIND_SPOT_SELECTION_PLAN_2026-04-20.md`，112-case replace-gate 之后的下一轮主线已选为 `cash-runtime divergence / convergence contract closure`：当前更高 ROI 的后续顺序，不是重开 `Phase 4`，也不是继续机械补单标 execution matrix，而是先把现有 cash-runtime blind spot 收口成更清晰的 fixed contract 边界，再决定哪些 `ledger.cash` 字段值得进入更广的 parity 约束。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `112` 个 case（`expected_parity = 52`、`intentional_divergence = 60`），但已有 cash-runtime family 已不再只是散落的 individual evidence，而是正式收口成 machine-readable contract surface；CLI 现支持 `--case cash_runtime_contract` 直达 23 条 cash-runtime family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 3`、`divergence_only = 4`、`divergence_then_convergence = 16`，因此 replace-gate 已能直接回答哪些 cash rows 是 benign parity 邻近面、哪些只该冻结 divergence、哪些必须 later convergence，同时 `ledger.cash` suite-wide parity 仍继续 deferred，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `112` 个 case（`expected_parity = 52`、`intentional_divergence = 60`），但更一般 runtime / portfolio family 也已不再只是散落的 tests / docs 叙事，而是正式收口成 machine-readable contract surface；CLI 现支持 `--case portfolio_runtime_contract` 直达 9 条 portfolio-runtime family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 5`、`divergence_then_convergence = 4`，因此 replace-gate 已能直接区分 multi-order cash-chain parity、rank-competition candidate filtering 与 same-day funding-chain continuity 这组更一般 portfolio-runtime 合同，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `112` 个 case（`expected_parity = 52`、`intentional_divergence = 60`），但已有 exact-order generic multi-order cash/runtime evidence 也已不再只埋在 tests / docs 叙事与 broader portfolio-runtime family 中，而是正式收口成 machine-readable contract surface；CLI 现支持 `--case exact_order_multi_order_contract` 直达 2 条 exact-order generic multi-order family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 1`、`divergence_then_convergence = 1`，因此 replace-gate 已能直接回答 exact-order generic multi-order bridge 本身是否已具备最小 parity + divergence closure，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 已从 `112` 个 case 扩到 `114` 个（`expected_parity = 52`、`intentional_divergence = 62`），并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` exact-order buy-side multi-level ask-depth VWAP hold divergence 与 symmetric bid/ask round-trip spread divergence 两个 pure orderbook price-path blind spot；这轮明确把“exact-order pure orderbook price-path 已有 representative pair”继续推进到“exact-order pure orderbook price-path 已具备最小 closure”，因此 policy-generated exact-order path 已不再只证明 ask-spread cash-limit 与 sell-side bid-depth VWAP 这组代表性 pair，也开始以 pure ask-depth walking 与 symmetric bid/ask reference split 明确证明：hint bridge 不会把更纯的 orderbook execution path 压回 legacy baseline，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_SINGLE_SYMBOL_CASH_RUNTIME_PLAN_2026-04-21.md` 完成：fixed shadow suite 已从 `114` 个 case 扩到 `116` 个（`expected_parity = 52`、`intentional_divergence = 64`），并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` exact-order 单标 run-end pending-proceeds carry divergence 与 exact-order 单标 two-day settlement-lag carry divergence 两个 cash-runtime base blind spot；这轮明确把“exact-order cash-runtime evidence 仍偏 multi-symbol same-day proceeds family”继续推进到“exact-order hint bridge 也覆盖 single-symbol base carry / settlement-lag family”，因此 replace-gate 已不再只能从更复杂 rotation slice 推断 exact-order cash-runtime，而是能直接从 single-symbol base pair 判断：hint bridge 不会把更基础的 terminal carry / later-settlement contract 压回 fixed-order bridge，且仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_TOPN_FUNDING_CHAIN_PLAN_2026-04-21.md` 完成：fixed shadow suite 已从 `116` 个 case 扩到 `117` 个（`expected_parity = 52`、`intentional_divergence = 65`），并继续补上真实 legacy `trade_function(df)` -> `LegacySignalAdapter` exact-order top_n same-day funding-chain divergence blind spot；这轮明确把“exact-order rank-competition benign parity”与“exact-order generic multi-order funding continuity”两个相邻 surface 各自成立，继续推进到“真实 policy-generated top_n path 上的 exact-order later-buy funding continuity 也已接通”，因此 replace-gate 已不再只能分别推断 candidate filtering benignity 与 generic funding continuity，而是能直接判断 exact-order hint bridge 在真实 top_n same-day later-buy path 上也稳定，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 broad `cash_runtime_contract` 与 narrow `exact_order_multi_order_contract` 之间缺失的 exact-order broader cash-runtime bridge family 现也已正式收口成 machine-readable contract surface；CLI 现支持 `--case exact_order_cash_runtime_contract` 直达 9 条 exact-order cash-runtime family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 1`、`divergence_only = 2`、`divergence_then_convergence = 6`，因此 replace-gate 已能直接回答 exact-order hint bridge 本身是否也具备 broader cash-runtime minimal closure，而不再只能从 broad cash-runtime family 或 generic multi-order exact-order family 间接推断，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 broad `portfolio_runtime_contract` 与 narrow `exact_order_multi_order_contract` 之间缺失的 exact-order broader portfolio-runtime bridge family 现也已正式收口成 machine-readable contract surface；CLI 现支持 `--case exact_order_portfolio_runtime_contract` 直达 4 条 exact-order portfolio-runtime family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 2`、`divergence_then_convergence = 2`，因此 replace-gate 已能直接回答 exact-order hint bridge 本身是否也具备 broader portfolio-runtime minimal closure，而不再只能从 broad portfolio-runtime family 或 generic multi-order exact-order family 间接推断，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 order-intent / limit-marketability / pure orderbook price-path / open-only liquidity 这组分散的 exact-order execution closure 现也已正式收口成 machine-readable contract surface；CLI 现支持 `--case exact_order_execution_runtime_contract` 直达 14 条 exact-order execution family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 2`、`divergence_only = 12`，因此 replace-gate 已能直接回答 exact-order hint bridge 本身是否也具备 broader execution-runtime minimal closure，而不再只能从多份 local closure note 间接拼接，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_BRIDGE_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但之前分别成立的 `exact_order_cash_runtime_contract`、`exact_order_portfolio_runtime_contract` 与 `exact_order_execution_runtime_contract` 三个相邻 exact-order surface 还不能直接回答 broader hint bridge 本身是否闭环；本轮已把这三者再向上收口成 `exact_order_bridge_contract` machine-readable contract surface，CLI 现支持 `--case exact_order_bridge_contract` 直达 27 条 exact-order bridge family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 5`、`divergence_only = 14`、`divergence_then_convergence = 8`，因此 replace-gate 已不再只能跨多个 selector 人工拼接，而是能直接回答 exact-order hint bridge 本身是否已经具备 broader minimal closure，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 execution guardrails、order-type / TIF、side-specific limit-marketability、pure orderbook price-path 与 open-only liquidity 这组分散的 broader execution evidence 之前还只能靠多条局部 note 人工拼接；本轮已把它们正式收口成 `execution_runtime_contract` machine-readable contract surface，CLI 现支持 `--case execution_runtime_contract` 直达 42 条 execution-runtime family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 4`、`divergence_only = 38`，因此 replace-gate 已能直接回答 broader execution-runtime family 本身是否已经具备 minimal closure，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 queue priority、control event、mixed lineage、stale-lineage ignore、post-cancel target resolution 与 terminal target 这组分散的 broader control evidence 之前还只能靠多条局部 note 人工拼接；本轮已把它们正式收口成 `control_runtime_contract` machine-readable contract surface，CLI 现支持 `--case control_runtime_contract` 直达 34 条 control-runtime family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 34`，因此 replace-gate 已能直接回答 broader control-runtime family 本身是否已经具备 minimal closure，同时仍不需要重开 `Phase 4`。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEDGER_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-22.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 `cash_runtime_contract` 与 `portfolio_runtime_contract` 这两个相邻 carry / funding surface 之前还只能靠双 selector 加局部 note 人工拼接；本轮已把它们正式再向上收口成 `ledger_runtime_contract` machine-readable contract surface，CLI 现支持 `--case ledger_runtime_contract` 直达 35 条 ledger-runtime family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 8`、`divergence_only = 5`、`divergence_then_convergence = 22`，因此 replace-gate 已能直接回答 broader ledger-runtime family 本身是否已经具备 minimal closure，同时 `ledger.cash` suite-wide parity 仍继续 deferred。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-22.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 `ledger_runtime_contract` / `execution_runtime_contract` / `control_runtime_contract` 这三个相邻 broader runtime surface 之前还只能靠三份 selector 人工拼接；本轮已把它们正式再向上收口成 `runtime_contract` machine-readable contract surface，CLI 现支持 `--case runtime_contract` 直达 111 条 broader runtime family cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 46`、`divergence_only = 43`、`divergence_then_convergence = 22`，因此 replace-gate 已能直接回答 broader runtime family 本身是否已经具备 minimal closure，而 6 条 baseline parity floor 仍继续留在 union 外。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_CONTRACT_CLOSURE_PLAN_2026-04-22.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 `runtime_contract` 只回答 `111` 条 broader runtime cases，而 `all` 只是 CLI convenience selector，不是 contract surface；本轮已把 `runtime_contract` 的 `111` 条 cases 与 `6` 条 baseline parity floor 正式再向上收口成 `replace_gate_contract` machine-readable contract surface，CLI 现支持 `--case replace_gate_contract` 直达当前全部 `117` 条 fixed shadow cases，`case_manifest.json` / `shadow_suite_manifest.json` 也已显式冻结 `benign_parity = 52`、`divergence_only = 43`、`divergence_then_convergence = 22`，因此 replace-gate 已不再只能依赖 `all + runtime_contract + raw suite counters` 人工拼接，而是能直接回答：当前 fixed shadow suite 本身是否已经构成独立的 machine-readable replace-gate boundary。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_ROLLOUT_GATE_PLAN_2026-04-22.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），但 `replace_gate_contract` 顶层闭环仍只回答“fixed shadow diagnostics 是否闭环”，不能直接回答“是否已可接 adapter / 是否已可 rollout”；本轮已把 `replace_gate` / `adapter_gate` / `rollout_gate` 三层边界正式拆开，并让 full-suite `v2_shadow` 的 `shadow_suite_manifest.json` 新增 machine-readable `gate_assessment`，显式冻结当前阶段为 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`，因此 replace-gate 闭环已不再会被误读成主项目接入或默认 cutover 已被批准。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_GATE_CHECKLIST_PLAN_2026-04-22.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 分层本身没有变化；但 `adapter_gate` / `rollout_gate` 现已不再只有粗粒度 blocker，而是继续冻结为 machine-readable checklist，显式区分 `replace_gate_boundary_closed = ready`、`fixed_shadow_only_boundary_lifted = blocked`、`suite_wide_ledger_cash_policy_decided = deferred`、`non_cli_adapter_contract_frozen = blocked`，以及 rollout 侧的 `adapter_gate_open / production_runtime_surfaces_closed / default_entrypoint_cutover_approved` 三项 blocked checklist，因此下一轮 gate-focused 推进已不再需要从叙事里猜测优先顺序。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_CONTRACT_PLAN_2026-04-22.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论仍保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 `adapter_gate` 中过粗的 `non_cli_adapter_contract_frozen` 已继续拆成 `adapter_input_contract_frozen`、`adapter_output_contract_frozen`、`adapter_consumer_boundary_frozen`、`adapter_invocation_ownership_frozen` 四条 blocked checklist，因此后续 adapter-focused 主线不再把“非 CLI contract 未冻结”误当成单点 blocker，而是可以围绕输入、输出、消费边界与调用 ownership 四层 contract gap 逐项推进。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_CONSUMER_BOUNDARY_PLAN_2026-04-22.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论依旧保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 `adapter_consumer_boundary_frozen` 现已不再只是“一句 CLI-only blocked 文案”，而是会在 manifest 中 machine-readably 冻结当前唯一允许的 `repo_local_cli_v2_shadow` surface，以及 `main_project_cli_entrypoint / main_project_runtime_chain / default_engine_entrypoint / web_surface / ai_surface / non_cli_adapter_callers` 这组仍 blocked 的消费边界，因此后续 adapter-focused 主线也开始具备稳定的 consumer-boundary matrix。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_INPUT_CONTRACT_PLAN_2026-04-23.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论继续保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 `adapter_input_contract_frozen` 现已不再只是“一句 CLI args blocked 文案”，而是会在 manifest 中 machine-readably 冻结当前输入面仍是 `argparse_cli`、`--case / --engine / --output-dir / --list-cases` 这组参数、`supported_selectors` / `supported_engine_modes` 清单、`full_suite_selector = all`、`partial_selector_support = enabled`，以及 `non_cli_request_object = not_frozen`，因此后续 adapter-focused 主线也开始具备稳定的 request-side contract evidence。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_OUTPUT_CONTRACT_PLAN_2026-04-23.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论继续保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 `adapter_output_contract_frozen` 现已不再只是“一句 CLI artifacts blocked 文案”，而是会在 manifest 中 machine-readably 冻结当前输出面仍是 `cli_shadow_json_artifacts`、suite-level `shadow_suite_manifest.json`、case-level `case_manifest.json / v1_result.json / v2_result.json / shadow_diff.json`、`shadow_suite_manifest.cases[].artifacts` 这条 artifact index surface，以及 `v1 / v2_shadow / v2` 三种 mode 下各自的 artifact presence，因此后续 adapter-focused 主线也开始具备稳定的 output-side contract evidence。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_INVOCATION_OWNERSHIP_PLAN_2026-04-23.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论继续保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 `adapter_invocation_ownership_frozen` 现已不再只是“一句 CLI-owned blocked 文案”，而是会在 manifest 中 machine-readably 冻结当前由 `run_shadow_suite` 负责 output root 与 suite manifest、由 `run_shadow_case` 负责 case dir 与 case manifest、由 `_write_json` 负责 JSON 持久化、由 `main` 负责 stdout progress / `list-cases` / unexpected-diff exit code 判定，以及 `non_cli_orchestrator = not_frozen`，因此后续 adapter-focused 主线也开始具备稳定的 orchestration-side contract evidence。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_FIXED_BOUNDARY_LIFT_PLAN_2026-04-23.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论继续保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 `fixed_shadow_only_boundary_lifted` 现已不再只是“一句 fixed-shadow-only blocked 文案”，而是会在 manifest 中 machine-readably 冻结当前 gate evidence 仍只覆盖 `full_suite_v2_shadow` 下的 `repo_local_fixed_shadow_suite`、`replace_gate_contract = 117` 与 `runtime_contract = 111 + baseline parity floor = 6` 这条 boundary composition，以及 `non_fixed_input_space / production_runtime_surface / default_entrypoint_surface = not_frozen`，因此后续 adapter-focused 主线也开始具备稳定的 fixed-boundary evidence。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEDGER_CASH_POLICY_DECISION_PLAN_2026-04-24.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论继续保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 `suite_wide_ledger_cash_policy_decided` 现已不再只是“一句 ledger.cash deferred 文案”，而是会在 manifest 中 machine-readably 冻结当前 suite-wide `ledger.cash` parity 仍是 `intentionally_deferred`、当前 relevant selector 仍是 `cash_runtime_contract / portfolio_runtime_contract / ledger_runtime_contract`，以及 intermediate ledger rows 仍包含 intentional divergence 与 later convergence path，因此后续 adapter-focused 主线也开始具备稳定的 ledger-cash policy evidence。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_API_PLAN_2026-04-25.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论继续保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 V2 内部现在新增 `ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter` Python API，`adapter_input_contract_frozen`、`adapter_output_contract_frozen`、`adapter_consumer_boundary_frozen` 与 `adapter_invocation_ownership_frozen` 四条 checklist 已从 CLI-only blocked 推进为 `ready` evidence，因此当前 adapter gate 不再被“只有 CLI 能调用”卡住，剩余不 ready 原因收敛为 fixed-shadow-only boundary 与 suite-wide ledger-cash policy。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_FIXED_BOUNDARY_RUNTIME_SURFACE_PLAN_2026-04-25.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论继续保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 `fixed_shadow_only_boundary_lifted` 现已不再把入口边界误写成 stale 的 `repo_local_cli_only`，而是显式冻结 `shadow_entry_boundary = repo_local_cli_and_python_adapter`、`allowed_shadow_entry_surfaces = [repo_local_cli_v2_shadow, repo_local_python_shadow_adapter]`、当前 `runtime_boundary_status = fixed_diagnostics_only`、`covered_surfaces = [repo_local_fixed_shadow_suite, repo_local_cli_v2_shadow, repo_local_python_shadow_adapter]`、`uncovered_surfaces = [non_fixed_input_space, production_runtime_surface, default_entrypoint_surface]` 与 `required_next_surface = non_fixed_runtime_surface_contract`，因此后续 fixed-shadow-only blocker 已被收口到 runtime-surface lifting，而不是 non-CLI invocation。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_NON_FIXED_RUNTIME_ADAPTER_CONTRACT_PLAN_2026-04-25.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 gate 顶层结论继续保持 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`；但 V2 内部现在新增 `RuntimeAdapterRequest / RuntimeAdapterResult / run_runtime_adapter`，`non_fixed_input_space` 已从 `not_frozen` 推进为 `v2_internal_runtime_adapter_frozen`，`fixed_shadow_only_boundary_lifted` 与新增的 `non_fixed_runtime_surface_contract_frozen` 均为 `ready`，因此 fixed-shadow-only blocker 已完成 runtime-surface lifting；剩余 adapter-gate blocker 收敛为 suite-wide `ledger.cash` parity deferred，production / default-entrypoint surface 继续留在 rollout gate。
- [x] `Phase 3` supporting line 已按 `projects/engine_v2/docs/ENGINE_V2_ADAPTER_GATE_LEDGER_CASH_ACCEPTANCE_PLAN_2026-04-25.md` 完成：fixed shadow suite 仍保持 `117` 个 case（`expected_parity = 52`、`intentional_divergence = 65`），且 `replace_gate = ready`、`adapter_gate = ready`、`rollout_gate = not_ready`；本轮不把 `ledger.cash` 提升为 suite-wide expected-parity contract，而是把 `suite_wide_ledger_cash_policy_decided` 从 deferred 推进为 ready，冻结 adapter-facing `ready_with_ledger_cash_caveat` policy，并让 `adapter_gate.blocking_reasons = []`；后续 blocker 已收敛到 rollout 层的 production runtime surface 与 default-entrypoint cutover。
- [ ] `Phase 4` `forced-closeout / house-rule` 组合继续延后
