# 验证指南

## 快速参考

**默认本地验证：**
```powershell
python tools/verify_changed.py
```

此命令按 `config/change-impact.json` 运行影响感知验证 - 针对你的变更的最小充分测试集。

**执行可自动化门禁：**
```powershell
python tools/verify_changed.py --execute
```

---

## 验证决策树

```
变更类型？
├─ 策略代码 (strategies/, strategy_library/)
│  ├─ 运行: python tools/llm_authoring_gate.py
│  ├─ 运行: python tools/verify_changed.py --execute
│  └─ 手动: 回测目标策略并对比结果
│
├─ 性能敏感 (backtest/engines/, backtest/panel_native/)
│  ├─ 运行: python tools/perf_smoke.py --quick
│  ├─ 运行: python tools/hotpath_smoke.py --quick
│  └─ 完整性能回归由 CI 检查
│
├─ 前端 (web/frontend/)
│  ├─ 运行: cd web/frontend && npm test
│  ├─ 运行: cd web/frontend && npm run build
│  └─ 手动: 浏览器中目视检查
│
├─ 后端 API (web/routes/)
│  ├─ 运行: pytest tests/test_web_api.py
│  └─ 运行: python tools/verify_changed.py --execute
│
├─ 配置 (config/)
│  ├─ 运行: pytest tests/test_config_sections.py
│  └─ 运行: python tools/verify_changed.py
│
└─ 其他变更
   └─ 运行: python tools/verify_changed.py --execute
```

---

## 门禁类型

### 本地门禁（提交前运行）

**`verify_changed.py` - 影响感知测试选择**
- 读取 `config/change-impact.json` 路由规则
- 只运行与变更相关的测试
- 未知路径 fail closed（需手动分类）

**`llm_authoring_gate.py` - 策略模板验证**
- 覆盖 rule/factor/panel scaffold
- 六个既有 canonical `codex_strategy` 命令和 `compile` 计划解释入口
- 结构化 backtest 产物
- Offline 引擎链

**`perf_smoke.py` - 快速性能检查**
- `--quick` 只验证命令和测量链
- 不构成性能回退证明
- Canonical baseline 比较由 CI/release 完成

**`test_import_boundaries.py` - 模块依赖强制执行**
- 检查活动产品源码的本地 import graph
- 禁止新增依赖环

---

### CI 门禁（PR 时自动）

由 `.github/workflows/full-ci.yml` 触发：
- `full_quality_gate` - 完整测试套件
- 覆盖率强制执行
- 类型检查（mypy）
- 集成测试
- 性能回归检测

---

### 手动门禁（由规划器列出）

- 策略目标回测对比
- 跨策略组合模拟
- Web UI 目视检查
- 论文可重现性验证

---

## 验证级别

**级别 1 - 快速（< 1 分钟）:**
```powershell
python tools/verify_changed.py
```

**级别 2 - 执行（< 5 分钟）:**
```powershell
python tools/verify_changed.py --execute
```

**级别 3 - 完整（仅 CI，~20 分钟）:**
- 由 `.github/workflows/full-ci.yml` 自动触发
- 包括覆盖率、类型、完整集成测试

---

## 按模块的验证要求

### 策略模板 / Authoring Capability
```powershell
python tools/llm_authoring_gate.py
```
必须持续覆盖 rule/factor/panel scaffold、六个既有 canonical `codex_strategy` 命令、`compile` 计划解释入口、结构化 backtest 产物和 offline 引擎链。

### 框架代码 / 架构变更
```powershell
python tools/perf_smoke.py --quick
```

### 热路径（行情切片、缓存、状态机、净值、批量调度、panel 路径）
```powershell
python tools/hotpath_smoke.py --quick
```

### 固定日期切片对比（推荐）
```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

### 无数据库时
```powershell
python tests/test_offline_smoke.py
```

---

## 特殊场景

### 修改合并/交易逻辑
必须提供**可复现验证**并记录在 PR 中。

### Generated 策略源码迭代
以本轮真实目标回测为验证，不要求额外运行性能 smoke。

### 触及 mark-to-market 路径
```powershell
python -m pytest tests/test_retired_compatibility_paths.py tests/test_panel_native_selection.py tests/test_offline_accounting_invariants.py tests/test_config_validation.py tests/test_dynamic_target_preflight.py -q
```
确认旧窗口强平/`tradable_only` 分支未回流。

---

## 完整质量门禁

完整 `full_quality_gate`、覆盖率、类型、前端全量测试和 release/D4 证据默认在 CI 或正式发布流程运行。

本地仍可按需显式执行：
```powershell
python tools/run_full_quality_gate.py
```

**注意：** 不能用本地规划器替代 required CI。

---

## 验证输出解读

### verify_changed.py 输出
```
✓ Selected test suite: strategy_authoring
✓ Running: pytest tests/test_llm_authoring.py
✓ Running: python tools/llm_authoring_gate.py
✓ All gates passed
```

### llm_authoring_gate.py 输出
```
✓ Rule scaffold: passed
✓ Factor scaffold: passed  
✓ Panel scaffold: passed
✓ 6 canonical commands: passed
✓ Structured output: passed
✓ Offline engine chain: passed
```

### 失败示例
```
✗ Test failed: test_strategy_validation
  AssertionError: Strategy missing required method compute_signals
  
→ 查看 strategies/API.md 了解必需方法
```

---

## 故障排查

见 `docs/TROUBLESHOOTING.md` 了解常见验证失败原因。

**常见问题：**
- 测试数据过期：重新生成 fixtures
- 配置漂移：检查 `config/config.ini`
- 导入边界违规：运行 `python tools/test_import_boundaries.py`
- 前视偏差：运行 `python tools/check_lookahead_bias.py`

---

## 相关文档

- **变更路由：** `docs/CHANGE_RECIPES.md`
- **系统手册：** `docs/handbook.md`
- **架构：** `docs/architecture/CURRENT_ARCHITECTURE.md`
- **Agent 规则：** `AGENTS.md`
