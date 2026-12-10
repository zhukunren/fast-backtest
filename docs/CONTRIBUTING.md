# 贡献指南

## 开始之前

请先阅读：
- `docs/QUICKSTART.md` - 安装和基本命令
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 系统架构
- `docs/CHANGE_RECIPES.md` - 按变更类型的验证路由

---

## 工作流程

### 1. 创建分支

```powershell
git checkout -b feature/your-feature-name
```

### 2. 进行修改

遵循现有代码风格和模式：
- Python 4 空格缩进，UTF-8 文件
- 使用 `snake_case` 命名
- 避免日志中使用 emoji（Windows 控制台编码风险）
- 查看邻近文件了解现有库和工具，不要重复添加

### 3. 本地验证

```powershell
# 影响感知验证
python tools/verify_changed.py

# 执行可自动化门禁
python tools/verify_changed.py --execute
```

### 4. 额外门禁（如适用）

**模板、scaffold、公共作者 API、Codex 工具或作者资料变更：**
```powershell
python tools/llm_authoring_gate.py
```

普通 generated 策略迭代以本轮真实目标回测验证；无效回测不能保存为合格结果。
作者门禁的完整覆盖不能用单个 compile 或单次回测替代。

**框架或架构变更，以及触及热路径时：**
```powershell
python tools/perf_smoke.py --quick
python tools/hotpath_smoke.py --quick
```

按规划器选择适用诊断；quick 仅检查命令与测量链，真实性能非回退仍由 canonical 协议证明。

**前端变更：**
```powershell
cd web/frontend
npm run test:unit
npm run build
```

**配置变更：**
```powershell
pytest tests/config/test_config_sections.py
```

### 5. 提交清晰的消息

```powershell
git commit -m "scope: 简洁描述"
```

**示例：**
- `strategy: 添加动量因子计算`
- `fix: 修复停牌股票交易逻辑`
- `perf: 优化 panel 加载性能`
- `docs: 更新快速开始指南`

### 6. 推送并创建 PR

```powershell
git push -u origin feature/your-feature-name
```

---

## PR 指南

### PR 标题
- 简洁（< 70 字符）
- 格式：`scope: description`

### PR 描述应包含
- **变更摘要：** 做了什么修改
- **测试内容：** 验证了哪些场景
- **阻塞功能：** 有哪些已知限制或未完成部分
- **关联 issue：** 链接相关问题

### PR 示例

```markdown
## 变更摘要
添加了多核并行化支持，将 panel 数据加载性能提升 3-5 倍。

## 测试内容
- 单元测试：`pytest tests/test_panel_parallel.py`
- 集成测试：完整回测与单核结果一致
- 性能测试：`python tools/perf_smoke.py --quick` 通过

## 阻塞功能
- 暂不支持 Windows 7（需要 Python 3.8+）

## 关联 issue
Fixes #123
```

### PR 检查清单

在提交 PR 前确认：
- [ ] 本地验证通过（`python tools/verify_changed.py --execute`）
- [ ] 相应门禁通过（策略/性能/前端）
- [ ] 提交消息清晰
- [ ] PR 描述完整
- [ ] 关联了相关 issue
- [ ] 更新了相关文档（如有必要）

---

## 代码风格

### 遵循现有模式

在修改前阅读相关文件：
- 查看 imports 了解使用的库
- 匹配命名约定
- 遵循相同的代码组织结构

### 不要添加不必要的注释

除非代码复杂到需要注释，否则避免添加。清晰的命名和结构比注释更好。

### 使用现有工具和库

检查项目是否已使用某个库，不要引入重复依赖：
```powershell
# 查看已使用的库
cat requirements.txt

# 搜索现有实现
rg "function_name" --type py
```

---

## 模块边界

### 尊重导入规则

```powershell
python tools/test_import_boundaries.py
```

详细规则见 `docs/architecture/MODULE_OWNERSHIP.md`（即将创建）。

### 主要边界

- **策略代码** 不应导入 `backtest` 内部模块
- **Web** 不应导入引擎实现细节
- **工具脚本** 可导入任何模块用于验证
- **测试** 可导入任何模块

---

## 确定性要求

### 必须排序

所有文件列表必须排序：
```python
sorted(os.listdir(...), key=str.casefold)
```

### 时序操作前排序

任何 `shift()` / `rolling` 之前必须按 `trade_date` 排序：
```python
df = df.sort_values(['stock_code', 'trade_date'])
df['prev_close'] = df.groupby('stock_code')['close'].shift(1)
```

---

## 测试要求

### 添加测试

新功能必须有测试覆盖：
- 单元测试：隔离测试单个函数/类
- 集成测试：测试模块交互
- E2E 测试：测试完整工作流

见 `docs/TESTING.md`（即将创建）了解详情。

### 测试组织

```
tests/
├── test_<module>_unit.py         # 单元测试
├── test_<module>_integration.py  # 集成测试
└── test_e2e_*.py                 # 端到端测试
```

---

## 文档更新

文档变更时需同步更新：
- `docs/README.md` - 文档索引
- 如涉及使用方式，更新根目录 `README.md`
- 如涉及验证/协议，更新 `docs/validation/pydantic.md`

---

## 策略开发特殊规则

### Codex 策略生产能力优先

模板、具体策略、能力注册/脚手架、策略检查与专项测试不受文件长度、圈复杂度、指标数或条件数棘轮限制。

### 验证要求

修改策略模板、scaffold、authoring capability、策略公共 API、静态检查、Codex 策略工具或作者文档时，必须运行：
```powershell
python tools/llm_authoring_gate.py
```

该门禁必须持续覆盖 rule/factor/panel scaffold、六个 canonical `codex_strategy` 命令、结构化 backtest 产物和 offline 引擎链。

---

## 性能敏感变更

修改模板、authoring 公共实现、框架代码或架构后必须通过规划器运行本地快速性能诊断：
```powershell
python tools/perf_smoke.py --quick
```

若改动触及热路径、行情切片、缓存、状态机、净值、批量调度或 panel 路径，还需补充：
```powershell
python tools/hotpath_smoke.py --quick
```

**注意：** `--quick` 只验证命令和测量链，不构成性能回退证明。Canonical baseline 比较由 CI/release 的默认协议完成。

---

## 安全要求

### 不要提交敏感信息

- 秘钥与密码不要提交到 git
- 使用 `.env` 文件或环境变量存储敏感配置
- 检查 `.gitignore` 确保敏感文件被排除

### 数据清理

`CLEAR_ALL_TABLES=1` 现仅清理 `config.paths.*` 输出目录内的 CSV/XLSX（更安全）。

---

## 沟通

### 提问前

1. 查看 `docs/TROUBLESHOOTING.md`
2. 搜索现有 issues
3. 阅读相关文档

### 提交 Issue

提供：
- 完整错误跟踪
- 复现步骤
- 环境详情（OS、Python 版本、依赖版本）
- 预期行为 vs 实际行为

---

## 发布流程

完整 `full_quality_gate`、覆盖率、类型、前端全量测试和 release/D4 证据默认在 CI 或正式发布流程运行。

本地仍可按需显式执行，但不能用本地规划器替代 required CI。

---

## 相关资源

完整导航见 [项目索引](README.md)，真实测试入口及 Windows 环境见 [测试指南](TESTING.md)。

- **快速开始：** `docs/QUICKSTART.md`
- **故障排查：** `docs/TROUBLESHOOTING.md`
- **验证指南：** `docs/guides/VERIFICATION_GUIDE.md`
- **架构文档：** `docs/architecture/CURRENT_ARCHITECTURE.md`
- **变更路由：** `docs/CHANGE_RECIPES.md`
- **Agent 规则：** `AGENTS.md`

---

## 感谢贡献！

你的贡献让这个项目变得更好。如有问题，随时提问。
