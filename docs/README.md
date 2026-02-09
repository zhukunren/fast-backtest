# 文档总览与组织规范

本文件作为 **文档索引** 和 **组织规范**，用于解决“文档分散、难以定位”的问题。
所有对外说明、架构说明、验证/运维/AI 使用说明都应在此处可被快速定位。

---

## 1. 文档总览（入口）

### 1.1 主入口
- 项目介绍与快速开始：`README.md`
- 依赖安装：`requirements.txt`（根目录，pip 安装）
- 代理/协作者指引：`AGENTS.md`
- Claude 使用说明：`CLAUDE.md`
- 合并版使用手册：`docs/handbook.md`（含信号预检/候补 TopN、TAG 控制台汇总说明与多因子框架改造方向，2026-02-06 更新）
  - 涨跌停幅现已内置板块推断，config 可不填（详见手册第 10 节）

### 1.2 体系架构与系统概览
- 简要架构说明：`docs/architecture/README.md`
- 完整系统归档总结：`docs/archive/COMPLETE_SYSTEM_SUMMARY.txt`
- 架构图与依赖关系：`docs/graphs/`（dot/png + README）

### 1.3 校验与数据契约
- Pydantic 校验与抽样开关：`docs/validation/pydantic.md`

### 1.4 AI 策略工作流
（已统一迁移到 docs/ai/）
- AI 使用指南：`docs/ai/README.md`
- AI 架构说明：`docs/ai/AI_ARCHITECTURE.md`
- AI Web 指南：`docs/ai/WEB_GUIDE.md`
- AI 日志指南：`docs/ai/LOGGING_GUIDE.md`
- 默认提供者：Qwen（兼容 OpenAI，默认模型 qwen3-max）

---

## 2. 文档目录结构规范

```
docs/
├── README.md                  # 本文档：索引与规范
├── architecture/              # 架构说明（高层次、模块关系）
├── validation/                # 数据验证/契约/校验
├── ai/                        # AI 相关文档
├── graphs/                    # 依赖/调用图（dot/png）
└── archive/                   # 归档类历史说明（不再频繁更新）
```

**约定：**
- “对外使用/配置说明”优先放到根目录 `README.md`
- “内部架构/历史总结”放在 `docs/architecture/` 与 `docs/archive/`
- “验证规范/模型说明”放在 `docs/validation/`
- “AI 使用/架构/日志”放在 `docs/ai/`

---

## 3. 文档维护规则

### 3.1 新增文档放置原则
1. **用户使用类** → `README.md`
2. **核心架构** → `docs/architecture/`
3. **验证/契约/模型** → `docs/validation/`
4. **AI/生成策略** → `docs/ai/`
5. **历史归档** → `docs/archive/`

### 3.2 命名约束
- 使用英文小写 + 下划线或短横线
- 避免重复（例如不要同时存在 *SYSTEM_SUMMARY.md* 与 *COMPLETE_SYSTEM_SUMMARY.md*）

### 3.3 更新同步要求
文档有变更时，请同步更新：
- `docs/README.md` 索引
- `README.md` 中的“文档入口”
- `AGENTS.md` 中的参考路径

---

## 4. 推荐的文档入口布局（供 README 引用）

```
文档入口:
  - docs/README.md
  - docs/handbook.md
  - docs/validation/pydantic.md
  - docs/ai/README.md
```

---

## 5. 迁移记录（防止重复）

已迁移文档（保留占位文件）：
- `ai/README.md` → `docs/ai/README.md`
- `ai/AI_ARCHITECTURE.md` → `docs/ai/AI_ARCHITECTURE.md`
- `ai/WEB_GUIDE.md` → `docs/ai/WEB_GUIDE.md`
- `ai/LOGGING_GUIDE.md` → `docs/ai/LOGGING_GUIDE.md`
- `PYDANTIC_VALIDATION.md` → `docs/validation/pydantic.md`
- `IMPROVEMENTS_SUMMARY.md` → `docs/archive/IMPROVEMENTS_SUMMARY.md`
- `docs/COMPLETE_SYSTEM_SUMMARY.txt` → `docs/archive/COMPLETE_SYSTEM_SUMMARY.txt`

---

## 6. 快速索引

| 文档 | 路径 | 用途 |
|------|------|------|
| 项目总览 | `README.md` | 入门与使用 |
| 代理指南 | `AGENTS.md` | 协作与维护 |
| 使用手册 | `docs/handbook.md` | 合并版综合说明 |
| 架构概览 | `docs/architecture/README.md` | 架构入口与图谱导航 |
| Pydantic 校验 | `docs/validation/pydantic.md` | 数据契约 |
| AI 使用指南 | `docs/ai/README.md` | AI 策略迭代 |
| 系统归档 | `docs/archive/COMPLETE_SYSTEM_SUMMARY.txt` | 历史完整总结 |
| 图谱 | `docs/graphs/` | 模块依赖 |
