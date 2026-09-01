# V2 V3 Isolation Policy (2026-04-12; superseded 2026-09-01)

## 1. 文档定位

本文档把 V2 / V3 并行孵化时的隔离规则正式冻结下来，目标只有一个：

- 避免 V2、V3、主项目与 integration 改动在同一 worktree / 同一分支 / 同一暂存区里相互污染

这不是新的架构愿景文档，而是执行层面的工程隔离规则。

> **迁移状态（2026-09-01）**：V2、V3 已从本仓库的 `projects/` 路径迁移到主项目上级目录的
> `../engine_v2/`、`../engine_v3/`。下文关于 monorepo 内嵌目录的规则保留为迁移前历史记录；
> 当前主项目不再跟踪、构建或测试这两个目录。上级目录中保留的 `急速回测_重构版_v2`、
> `急速回测_重构版_v3` 是旧分支 worktree，不是新的 canonical 目录。

## 2. 为什么现在需要这份规则

同一仓库里同时推进 V2 与 V3，本身没有问题；真正的问题是：

- 两条线如果共享一个 worktree
- 共享一个 branch
- 共享一个 git index / staging area

那么即使逻辑上说“这轮只动 V3”，提交时也仍然可能把 V2 或根目录文件一起带进去。

因此，必须把“逻辑隔离”升级成“物理隔离 + 提交流水守卫”。

## 3. 正式结论

V2 / V3 并行孵化的标准做法固定为：

1. 同仓库继续保留 monorepo
2. V2 / V3 / integration 各自使用独立 worktree
3. 各自使用独立 branch 前缀
4. 用 repo-local pre-commit guard 拦截跨线 staged paths
5. 所有跨线修改都归类为 integration 轮次，不允许伪装成 V2-only 或 V3-only

## 4. 标准工作区布局

建议固定成三条线：

- `track/v2/...`：只处理 `projects/engine_v2/`
- `track/v3/...`：只处理 `projects/engine_v3/`
- `integration/...`：处理根目录、共享文档、跨线桥接、公共脚本、主项目入口等

建议 worktree 布局：

```text
<repo>                   # integration worktree
<repo>_v2                # V2-only worktree
<repo>_v3                # V3-only worktree
```

## 5. 范围规则

### 5.1 V2-only

当 branch 被归类为 `v2` 时，staged paths 只允许落在：

- `projects/engine_v2/`

其余路径一律视为越界，包括：

- 根目录 `docs/`
- 根目录 `tests/`
- 根目录 `tools/`
- `projects/engine_v3/`

### 5.2 V3-only

当 branch 被归类为 `v3` 时，staged paths 只允许落在：

- `projects/engine_v3/`

其余路径一律视为越界，包括：

- 根目录 `docs/`
- 根目录 `tests/`
- 根目录 `tools/`
- `projects/engine_v2/`

### 5.3 integration-only

只有被归类为 `integration` 的 branch，才允许处理：

- 根目录 `docs/`
- 根目录 `tests/`
- 根目录 `tools/`
- `main.py`
- `app/`
- `projects/engine_v2/` 与 `projects/engine_v3/` 的桥接或公共规则调整

## 6. Branch 前缀规则

guard 当前识别以下前缀：

- `track/v2...`
- `v2/...`
- `engine-v2/...`
- `engine_v2/...`
- `track/v3...`
- `v3/...`
- `engine-v3/...`
- `engine_v3/...`
- `integration/...`
- `track/integration...`

不匹配这些前缀的 branch 暂时不强制拦截，但也不应承担正式 V2/V3 主线工作。

## 7. Hook 与守卫

repo-local guard 由以下文件组成：

- `.githooks/pre-commit`
- `tools/git_path_guard.py`

作用：

- pre-commit 时读取当前 branch
- 自动识别当前属于 `v2 / v3 / integration / unclassified`
- 检查 staged paths 是否越界
- 越界则直接拒绝提交，并打印违规路径

## 8. 安装与启用

在每个需要启用 guard 的 checkout 中执行：

```powershell
git config --local core.hooksPath .githooks
```

这只修改当前仓库的本地 Git 配置。建议创建独立工作树时使用：

```powershell
git worktree add "..\<repo>_v2" -b track/v2/main HEAD
git worktree add "..\<repo>_v3" -b track/v3/main HEAD
git worktree add "..\<repo>_integration" -b integration/main HEAD
```

启用后：

- 在 `track/v2/...` 上提交通常只能提交 `projects/engine_v2/`
- 在 `track/v3/...` 上提交通常只能提交 `projects/engine_v3/`
- 跨线改动必须切到 `integration/...`

## 9. 建议的日常流程

### 9.1 V2 轮次

1. 进入 V2 worktree
2. 确认当前 branch 是 `track/v2/...`
3. 先写 V2 文档
4. 只改 `projects/engine_v2/`
5. 跑 V2 测试
6. 提交

### 9.2 V3 轮次

1. 进入 V3 worktree
2. 确认当前 branch 是 `track/v3/...`
3. 先写 V3 文档
4. 只改 `projects/engine_v3/`
5. 跑 V3 测试
6. 提交

### 9.3 integration 轮次

1. 进入 integration worktree
2. 切到 `integration/...`
3. 明确这是跨线轮次
4. 允许修改根目录文档、公共脚本、桥接与共享规则
5. 按 integration 范围跑测试
6. 提交

## 10. 当前仓库的最低落地要求

从本文档生效起，至少做到：

1. V2 / V3 不再共用一个 worktree 做正式主线开发
2. V2 / V3 不再在同一 branch 上并行滚动
3. pre-commit guard 默认启用
4. 根目录文档与公共脚本修改，统一放到 integration 轮次

## 11. 验证记录

本轮已完成以下最小验证：

```powershell
python -m pytest tests/test_git_path_guard.py -q
python tools/git_path_guard.py --branch track/v3/main --paths projects/engine_v3/src/engine_v3/cli.py
git config --get core.hooksPath
```

验证结果：

- `tests/test_git_path_guard.py` 通过
- `track/v3` + `projects/engine_v3/...` 路径检查通过
- repo-local hooksPath 当前已设置为 `.githooks`
- 当前仓库已实际创建：
  - `<workspace>_v2` -> `track/v2/main`
  - `<workspace>_v3` -> `track/v3/main`

## 12. 不做什么

当前不做：

- 立即拆成两个 repo
- 引入复杂 CI 编排器
- 引入多层 branch policy 平台

先用 `worktree + branch prefix + staged-path guard` 解决 80% 的真实污染风险。

## 13. 何时再升级策略

只有出现以下信号时，才考虑从 monorepo 升级到多 repo：

- V2 / V3 依赖树显著分叉
- 发布节奏完全不同
- CI / packaging / deploy 流程长期独立
- integration 频率明显低于各自独立开发频率

在那之前，当前这套隔离规则已经是成本最低、收益最高的合理做法。

迁移后的实际规则是：V2/V3 在 sibling 项目内独立维护依赖、测试和发布；主项目 CI、Dependabot、
release audit 和产品文档不再把 `projects/engine_v2/`、`projects/engine_v3/` 当作存在的目录。
