# Solomon C1 精确算法正式结果

本目录对应批次 `20261212_041006_exact_reconciled`。优化 DP 是主算法，CP-SAT 独立交叉验证。两者均按逐弧四舍五入后的整数总距离求最小值。详见[实验报告](../../../docs/exact_performance.md)和[图表说明](../../../report/figures/README.md)。

## 四档结果

每档 9 个算例（C101–C109），每种求解器每例以种子 42 单线程重复 5 次。下表用各档 45 次耗时求算术平均，计时包含最优性证明。重复计时用于观察同机波动。

| 客户数 | 交叉核验通过 | DP 平均秒数 | CP-SAT 平均秒数 | CP-SAT / DP 均值比 |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 45/45 | 0.0197 | 0.0055 | 0.28 |
| 25 | 45/45 | 0.0581 | 0.0851 | 1.47 |
| 50 | 45/45 | 0.0855 | 0.7343 | 8.59 |
| 100 | 45/45 | 0.4179 | 15.0148 | 35.93 |

[逐规模汇总](scale_summary.csv) · [逐算例汇总](instance_summary.csv) · [逐次耗时](paired_timings.csv) · [交叉核验](exact_check.csv)

![四档平均耗时、单次观测及箱线统计](figures/timing.png)

## 记录与来源

- [run_meta.json](run_meta.json) 保存配置、输入哈希、软件环境、来源批次和筛选规则。求解时基线为 `930017a`，工作区有改动。原测和补测的源码摘要见 [provenance/](provenance/) 下的两份原始元数据。
- [runs.jsonl](runs.jsonl) 有 360 份最终解，[traces.jsonl](traces.jsonl) 有 920 条改善事件。按原始 `run_id` 关联。每个规模、算例、种子和重复序号对应一对求解记录。
- 100 客户档中原测有 3 次 CP-SAT 未证优。汇总时对 C107–C109 的两个求解器整组替换 30 条记录，详见 [replacements.csv](replacements.csv)。保留替换映射，旧结果不参与汇总。原测和补测的完整工作目录留在本地。
- [前缀逐次对照](prefix_timings.csv)、[逐例统计](prefix_instances.csv) 和 [逐规模统计](prefix_summary.csv) 覆盖 11–13 客户的 135 对基础 DP 与优化 DP 实验。[10 ms 压力测试](short_budget.csv) 共 72 次。两类附加实验均不计入上表。

## 图表

[论文矢量图](../../../report/figures/exact/) · [LaTeX 表格](../../../report/src/tables/exact/) · [高清预览与绘图数据](figures/)

| 图表 | 对应记录 |
| --- | --- |
| [求解流程](figures/method.png) | [算法设计](../../../report/src/sections/02_exact.tex) |
| [耗时对比](figures/timing.png) · [逐例耗时比](figures/ratios.png) | [配对耗时](paired_timings.csv) · [前缀对照](prefix_timings.csv) |
| [C104 收敛曲线](figures/convergence.png) | [事件明细](figures/convergence.csv)，每档第 1 次运行 |
| [短预算差距](figures/gaps.png) | [差距明细](figures/gaps.csv)，空值表示未找到可行解 |
| [C104 车辆路径](figures/routes.png) · [四页图集](figures/C104_atlas.pdf) | [逐车路线、载重和距离](figures/C104_routes.csv) |

单幅路线详图按客户规模提供 [10](figures/C104_010.pdf)、[25](figures/C104_025.pdf)、[50](figures/C104_050.pdf)、[100](figures/C104_100.pdf) 客户版本。

## 核验与复现

在安装了项目依赖的仓库根目录执行 `make validate BATCH_DIR=results/published/exact`，可离线复算路线和目标值。文件完整性可按 [checksums.csv](checksums.csv) 中相对于本目录的路径和 SHA-256 校验。清单覆盖本目录数据与图表，不含说明和清单自身。按[复现步骤](../../../report/figures/README.md#精确算法图表的复现)可以从该副本重绘，无需重新求解。
