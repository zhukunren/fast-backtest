# Archive

历史计划、审查、报告和已完成修复记录不再复制保存在活动工作树中，避免旧事实与当前文档并存。

当前事实以 `docs/handbook.md` 和 `docs/architecture/CURRENT_ARCHITECTURE.md` 为准。需要历史材料时使用：

```powershell
git log -- docs/archive
git show <commit>:docs/archive/<path>
```
