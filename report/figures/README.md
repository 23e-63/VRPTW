# 报告入稿图表来源登记（`report/figures/`）

本目录仅存放最终入选研究报告或汇报材料的定稿图表（由 `results/<batch_id>/figures/` 经导出脚本或手工绘制/精选复制而来），按公共与四类算法模块分子目录隔离：

- `common/`（`@23e-63` 统筹）：问题示意图、四算法主基准横向对比与收敛曲线总图
- `exact/`（`@23e-63`）：CP-SAT 建模结构图、`n=10` 与 DP 核验相关图表
- `heuristic/`（`@yummyGiveEnergy`）：最便宜插入 / 2-opt / relocate / swap 示意图、纯插入 vs `+LS` 对照图
- `aco/`（`@Hub-LTXdev`）：ACO 流程图、正常信息素 vs 固定等量信息素消融图
- `lns/`（`@Tr1kz7`）：LNS 破坏修复示意图、交替移除 vs 纯随机移除消融图

图表须列出对应数据版本、批次编号、源码提交和重现命令。不得使用其他数据版本的示例图作为正式实验结果。

## 蚁群算法章节（R1G3）

章节插图使用黑白矢量 PDF。图名按内容固定，图号由整篇报告自动编排。表格在章节源文件中直接排版。调参求解提交为 `fb37af9` 和 `60a4d68`，归档脚本为 `1c580b2`，冻结选择为 `ef28588`。独立验证与消融的求解提交为 `0b8ba25`。两次实验的环境和工作区状态以各批次元数据为准。

| 图件 | 数据来源与定位 |
|---|---|
| `flow.pdf` | 依据 `src/vrptw/solvers/aco/` 中的求解、构造与更新逻辑绘制。可编辑源文件为 `aco/flow.tex`。 |
| `route.pdf` | 独立验证批次 `20261221_005409_996642_validation_R1G3TEST010001A01`，IB、种子 42。路线取自逐次记录，坐标、起止时间和距离矩阵取自该实例 JSON。 |
| `screening.pdf` | 调参第一阶段 50 个有效批次，使用 `figures/02_main_effects.csv` 和 `summary/parameter_results.csv`。 |
| `progression.pdf` | 由调参归档 summary/parameter_results.csv 的三个阶段排名及 summary/selection.json 生成。配置名后缀沿用初筛组内名次，初筛列只展示进入复筛的 12 组配置。 |
| `finalists.pdf` | 调参第三阶段 50 个有效批次，使用 `stage_3/ranking.csv` 和 `figures/06_convergence.csv`。 |
| `validation.pdf` | 验证分区 80 个批次的 `summary/comparison.csv` 和 `summary/instance_summary.csv`。最优值来自 `results/published/exact/test/` 的已证最优记录。 |
| `ablation.pdf` | 消融分区 80 个批次的 `figures/11_convergence.csv`。以每个完整轮次末的历史最短距离为准。 |
| `budgets.pdf` | 验证与消融的 `summary/pairs.csv` 按规模、实例编号及共同种子 42、43、44 配对。两个条件均以 IB 为基线计算 MMAS 的改善率，再按实例平均。 |

调参根目录为 `results/tuning/aco_r1g3_final/`，验证与消融根目录分别为 `results/evaluation/aco_r1g3/validation/` 和 `results/evaluation/aco_r1g3/ablation/`。完整批次号、替换关系和指纹见调参根目录及 `results/evaluation/aco_r1g3/` 下各自的 `provenance/replacement_manifest.json`。原始实验输出按仓库约定留在实验机器上。已入稿的 PDF 可直接编译，无需本地批次。

在实验机器仓库根目录运行以下命令重新制图。脚本先核对归档哈希，不运行求解器。需要 Matplotlib、Pandas、NumPy 和中文字体（微软雅黑、Noto Sans CJK SC 或黑体）。

```powershell
python -m scripts.aco_paper_figures
Push-Location report/figures/aco
xelatex -halt-on-error flow.tex
Pop-Location
```
