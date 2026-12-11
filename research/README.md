# 研究工作区

这里保存单仓开发时使用的策略草稿、批量实验定义、论文和复算工具。产品源码包、wheel 和公开源码导出均排除 `research/`。

## 策略与批量实验

- [策略草稿与实验](strategies/) 使用 `strategy_library.generated.<名称>`。直接放在该目录的候选参与日常批量发现，子目录按实验保管源文件。按模块名运行、指定实验目录和完整检查的方法见[实验索引](strategies/README.md)。
- [产品策略库](../strategy_library/) 保存已发布配置、部署清单和公开 Python 接口需要的源码。同名模块优先读取产品库。发布配置应绑定产品库中的实际文件，这样独立安装也能复现。
- [Strategy Lab 负载](strategy_lab/workloads/) 按实验目录保存模块和固定条件。批量执行器和作者合同位于[Strategy Lab](../projects/strategy_lab/README.md)。

## 论文与复算

- [投稿材料与论文复现](papers/paper_submission/README.md)和[中文投稿材料](papers/chinese_journal_submission/README.md)保存稿件、图片与附录。
- [Q2 研究工具](paper_q2_study/)和[ESWA 实验工具](eswa_experiments/)保存计算与校验代码。已有 Q2 命令继续从仓库根目录运行 `python -m projects.paper_q2_study --help`。ESWA 命令与固定输入见[实验协议](papers/paper_submission/ESWA_EXECUTABLE_PROTOCOL.md)。
- 执行日志、批次数据库和新产生的结果写到 `output/`。正式证据按[存储治理](../docs/STORAGE_GOVERNANCE.md)归档。
