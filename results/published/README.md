# 正式实验结果

本目录随 Git 分发。每个模块保留当前入稿版本，历史版本可通过提交记录查阅。实际批次号从 `run_meta.json` 读取，原始 `run_id` 用于关联运行与轨迹。

| 目录 | 内容 |
| --- | --- |
| [exact/](exact/) | 精确求解、独立求解器交叉核验与限时统计 |
| [heuristic/](heuristic/) | 最便宜插入与局部搜索的逐次结果 |
| [aco/](aco/) | [蚁群独立验证及跨平台复核指南](aco/README.md) · [调参](tuning/aco/) · [消融](ablations/aco/) |
| [lns/](lns/) | 大邻域搜索的逐种子结果 |
| [benchmark/](benchmark/) | 相同预算下的四算法主实验与跨算法汇总 |
| [ablations/](ablations/) | 配对消融实验，按算法和对照项分组 |
| [tuning/](tuning/) | 调参记录、参数选择依据与最终选定配置 |

只有占位文件的目录尚无正式数据。本期精确专项为每个实例每端一次计时，与团队主基准分开统计。

## 发布方法

1. 在仓库根目录运行实验。普通批次写入 `results/<batch_id>/`，探索性调参写入 `results/tuning/<batch_id>/`。这两类输出默认留在本地。
2. 用 `make validate BATCH_DIR=results/<batch_id>` 复核路线。确认规模、算例、变体、种子和重复次数完整，另行核对目标值与停止状态。超时、未找到解和补测记录均需说明。
3. 完整复制预注册批次的 `run_meta.json`、`runs.jsonl`、`traces.jsonl`、配套 CSV 和必要图表。合并批次保留来源及替换关系。更新时检查旧文件是否仍适用，避免混入上一批数据。
4. 论文使用的矢量图和表格统一放在 [report/figures](../../report/figures/) 和 [report/src/tables](../../report/src/tables/)。模块的 `figures/` 存放预览图、补充图和绘图数据。同步登记[来源](../../report/figures/README.md)。
5. 对发布副本再次运行校验，检查 Git 差异。运行日志、压缩包、个人路径和临时文件留在本地。重新分析或绘图时先复制到一个新的本地批次目录，避免覆盖已发布数据。
