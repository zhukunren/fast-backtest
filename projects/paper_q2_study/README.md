# JSS 论文复算与审稿材料

从仓库根目录运行 `python -m projects.paper_q2_study`。入口复用现有 JSS 统计、表图和打包实现。
研究设计、冻结输入位置和投稿材料见[当前论文工作线](../../research/papers/paper_submission/current_q2/README.md)。

## 复算与表图

将现有审稿附件解压到新的工作目录。使用附件注明的 CPython 3.12 和数值依赖，绘图使用 Matplotlib 3.11.2。

```powershell
$bundle = 'output/pdf/JSS_Ready_20261201/JSS_Review_Materials.zip'
$workspace = 'output/research/paper_q2_study/jss_reproduction'
Expand-Archive -LiteralPath $bundle -DestinationPath $workspace
python -m projects.paper_q2_study recompute --directory $workspace
python -m projects.paper_q2_study assets --directory $workspace
```

`recompute` 校验 `SHA256SUMS.json` 中的成员哈希、冻结协议身份和统计参考值，生成
`recomputed.json` 及 `tables/`。`assets` 使用该 JSON 和复验协议生成表格和图 2、图 3 的 PDF，
输出到该目录的 `tables/` 和 `figures/`。

## 重建审稿附件

```powershell
python -m projects.paper_q2_study review-bundle --output output/research/paper_q2_study/JSS_Review_Materials.zip
```

打包读取当前研究目录中的冻结观测、协议和候选源码。用两个入口分别重建到新文件，对照 ZIP 成员、
各成员 SHA-256 和包内的 `SHA256SUMS.json`。统计与表图对照使用同一附件的两个新解包目录。
比较 PDF 字节时，两次绘图使用同一 Matplotlib 版本及固定的 `SOURCE_DATE_EPOCH`。

已交付的 JSS 审稿附件在新解包目录内使用 `python reproduce.py` 和 `python reproduce.py --figures-only`。
较早的精简统计附件使用自带的 `python reproduce_statistical.py`。
