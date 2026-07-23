# 论文工作区

状态：进行中。这里的内容不表示论文已经完成、投稿、登记或发布。

本目录按研究主题管理论文源文件、协议和需要版本化的研究证据。仓库当前包含两项不同的论文工作，二者的研究问题和证据链不能混合。

## 研究项目

- `factor_audit/`：A 股因子研究中的 LLM 辅助代码搜索审计。当前主稿为 `factor_audit/manuscript.md`，仍是活动草稿。
- `control_plane/`：LLM 辅助量化策略开发的可审计 control-plane 研究。稿件、协议、任务、证据、模板及治理历史由 `control_plane/README.md` 索引；正式官方 API 确认实验尚未执行。

## 仓库边界

control-plane 论文的部分专属工具和测试目前仍位于以下主项目目录：

- `tools/paper_*.py`、`tools/export_paper_review_bundle.py` 和 `tools/export_llm_conformance_sources.py`
- `tests/test_paper_*.py`、`tests/test_export_paper_review_bundle.py` 和 `tests/test_export_llm_conformance_sources.py`
- `tests_support/paper_runtime_oracles.py`

这些路径不是待清理的重复副本。现有证据清单、协议修订记录和本地预注册 bundle 002 绑定了它们的相对路径、文件大小和 SHA-256；直接移动或用符号链接替代会使 fail-closed 复核失效。共享的 `core/`、`strategies/`、`trading/` 和通用 `tools/` 实现继续属于主项目，不复制到论文目录。

## 运行产物

可重建的运行产物继续写入已忽略的 `output/`，主要包括：

- `output/paper_control_plane/`
- `output/paper_models/`
- `output/paper_review_bundle/` 和 `output/paper_review_bundle.zip`
- `output/pdf/` 和 `output/pdf_render/`
- 因子审计稿引用的 `output/paper_experiments/`

运行产物不应为了目录整洁而搬入版本化论文源目录。需要作为论文证据提交的文件，应通过对应的显式 allowlist、manifest 和哈希流程纳入。

## 后续迁移约束

如果后续要把 control-plane 的工具和测试物理迁入本目录，必须将其作为一次版本化的研究治理变更处理：保留 A002k、A002l 及 bundle 001/001b/002 的原始字节；新增路径迁移 amendment 和新的编号 bundle；再同步 Python 导入、仓库根解析、pytest 收集路径、命令文档、审稿 allowlist 与新 manifest。不得静默覆盖历史 JSON、ZIP 或原地刷新既有预注册包。
