# 报告入稿图表来源登记（`report/figures/`）

本目录保留课程总稿、精确求解专项稿与补充材料使用的图表。课程总稿的四张图可按下表追溯。

| 图号 | 图件 | 数据与复核入口 |
|---|---|---|
| 图 1 | [整数路线搜索与独立核验](common/ir_flow.pdf) | [TikZ 源码](common/ir_flow.tex) · [整数路线搜索实现](../../src/vrptw/solvers/exact/integer_routes.py) |
| 图 2 | [距离超额分布](common/r1g3_primary.pdf) | [逐例核对表 7、表 8 及分布图](../verification/compare.py)，每种近似方法各 80 个算例均值，横轴为 0% 至 45%，各行同时列出均值和中位数 |
| 图 3 | [第 13 例两套路线](common/r1g3_routes_13.pdf) | [按归档重画](../verification/routes.py)，按端点识别共同路段，按行驶顺序复核时间窗，另见[服务时刻复算](../verification/delivery_case.py) |
| 图 4 | [蚁群平均历史最短距离](aco/ablation.pdf) | [固定 200 轮的归档](../../results/published/ablations/aco/)，[绘制四组曲线和 100 客户组的 MMAS 减 IB 差值](../verification/convergence.py)，[逐轮核对 100 客户组](../verification/experiment_checks.py) |

各模块的图件目录分工如下。

- `common/`（`@23e-63` 统筹）：问题示意图、四算法主基准横向对比与收敛曲线总图
- `exact/`（`@23e-63`）：R1G3 双端证优时间、逐例间隙与同距路线对照
- `heuristic/`（`@yummyGiveEnergy`）：最便宜插入 / 2-opt / relocate / swap 示意图、纯插入 vs `+LS` 对照图
- `aco/`（`@Hub-LTXdev`）：ACO 流程图、正常信息素 vs 固定等量信息素消融图
- `lns/`（`@Tr1kz7`）：LNS 破坏修复示意图、交替移除 vs 纯随机移除消融图

图表须列出对应数据版本、批次编号、源码提交和重现命令。不得使用其他数据版本的示例图作为正式实验结果。

## R1G3 四算法横向对比（common）

| 表格 | 数据来源与归档 | 生成脚本 |
|---|---|---|
| `r1g3_cross_algorithm.tex`、`r1g3_cross_protocol.tex` | 精确 `R1G3-exact-v1-test`（[归档](../../results/published/exact/test/)）；启发式 `r1g3_heuristic_test`（[归档](../../results/published/heuristic/r1g3_independent_test/)）；LNS `lns-r1g3-test-1w-shared-init-20261217-131954`（[归档](../../results/published/lns/test-shared-init/)）；ACO 验证 80 批（[归档](../../results/published/aco/)，汇总见 [summary](../../results/published/aco/summary/)）。 | `src/vrptw/analysis/cross_algorithm.py`（`python -m vrptw.analysis.cross_algorithm`） |

在完整合编仓库根目录执行 `PYTHONPATH=src python -m vrptw.analysis.cross_algorithm --check`，按算例、规模、种子、时限和配置核对四份发布记录及环境信息，并比对两份表格的生成文本。独立测试合计 960 次，四种主要配置合计 640 次。ACO 两配置各用种子 42、43、44，每组共 120 次。单次时限为 30、60、120、300 秒，每组累计预算上限为 1、2、4、10 小时。

对启发式、LNS 和 ACO，脚本读取逐次记录的可行性与目标值复核字段，并核对已发布的统计 CSV。对精确两端，脚本核对证优状态、终止原因和证优记录的上下界等信息。它不会为精确记录调用同一个路线标记检查，也不逐车重放路线或重新证明下界。精确端的路线、轨迹和证明须在锁定版本按[复核说明](../复核说明.md)另核。

[分规模距离超额图](common/r1g3_cross_excess.pdf) 作为扩展对照材料保留，沿用上表四份 R1G3 冻结归档（输入基线 cfe1590）。[独立制图脚本](../../scripts/cross_algorithm_figure.py) 运行汇总表校验，再以整数距离按算例、配置计算 320 个有理数均值，核对表内 16 个非精确配置分组超额。每组圆点按算例编号排列，黑色菱形为 20 个算例的等权平均，不取种子最短值。在安装分析依赖并具备中文字体的仓库根目录执行以下命令。

```sh
PYTHONPATH=src python scripts/cross_algorithm_figure.py --check
PYTHONPATH=src python scripts/cross_algorithm_figure.py
```

## R1G3 精确求解专项

图中的“独立端”包含前后两个阶段。Routing 构造并改进可行解，CP-SAT 使用其提示继续搜索和证明。两阶段共用一个时限。记录中的 `cp_` 字段对应这套完整流程。

|文件|依据|说明|
|---|---|---|
|[r1g3_proofs.pdf](exact/r1g3_proofs.pdf)|`R1G3-exact-v1-test`，独立测试 80 个算例、160 份计时记录|各尺度完成证优的累计算例数。使用原始终止时间，未证记录留在分母内|
|[r1g3_gaps.pdf](exact/r1g3_gaps.pdf)|`R1G3-exact-v1-test`，50 和 100 客户各 20 个算例|逐例比较独立端间隙与可缩短比例，外圈标出 3 次计时异常|
|[r1g3_equal_cost.pdf](exact/r1g3_equal_cost.pdf)|`R1G3-exact-v1-tune`，算例 `R1G3TUNE025020A01`|调参区唯一的同最优成本异车数算例。灰色为两端共有的访问序列，突出展示不同的分组|

数据冻结为 `fe286fb`，算法与排程锁为 `c278e5c`，调参区使用同一算法提交。独立测试与原题读取 `a3a66d8` 解封后的同一清单。生成器为 [study_figures.py](../../src/vrptw/analysis/study_figures.py)。精确求解的代码锁包含本轮合编前的求解器和实验目录。请按[复核说明](../复核说明.md)在冻结版本的临时副本中执行复核与制图，保留原有指纹校验。用 `make report-study` 编译专项报告。

脚本同步生成 `report/src/tables/exact/r1g3_{overview,inputs,test,evidence,clock,standard,routes,details,decomposition,series}.tex`。补充材料中的分解表按每例下界、可行距离及已证最优值计算四列均值，标准题表按系列统计双证、仅 IR 证优和未证优题数。输入统计取自 [quality.csv](../../data/quality.csv)，按十进制四舍五入保留两位小数。首解超额按轨迹的首个可行距离相对最优值逐例计算，首解表取中位数。两端距离比较表的阶段按最先达到最终距离的来源计数，同值不改归属。计时异常表列出 UTC 跨度与单调时钟用时相差超过 1 秒的组次、编号和上下界。标准题按两端分别给出下界、可行距离与终止用时。逐例附表按原编号并列 50 和 100 客户组的 40 份限时结果。路线表按两端原始车号列出含出发、回仓的完整序列，以及回放核验的载重、回仓时刻和距离。说明段落对应本期结果，复用脚本制作其他版本时应另行撰写。

图表只使用已审查的运行。墙钟计时不能通过重跑得到逐字节相同的结果。不同版本的 Matplotlib 或字体子集工具也可能改变 PDF 字节，以表中数值和原始路径作复核依据。

### 图形解读和原始数据

- 证优曲线为阶梯函数。横轴按秒使用以 10 为底的对数刻度，四个面板共享轴范围。每组 20 个算例，累计计入预算内返回且审核通过的最优证明。所有计时均为正数，缺失或非正时间会终止制图。IR 四层均到达 20，独立端在前两层到达 20，在后两层为 0。见 [逐次记录](../../results/published/exact/test/runs.csv) 和 [分层表](../../results/published/exact/solvers.csv)。
- 距离图按规模内的原始编号排序。设独立端可行值和下界为 $z$ 和 $\ell$，全局最优值为 $O$。方框为 $100(z-\ell)/z$，圆点为 $100(z-O)/z$。连线仅表示二者之差。10 和 25 客户各 20 个算例的两项均为零，图中仅绘制有差异的两个大规模层。50 客户组均值为 9.72% 和 2.04%，100 客户组为 19.69% 和 6.39%。缺少证明或上下界不一致时拒绝出图。详见 [逐例表](../../results/published/exact/paired.csv) 和 [计时审查](../../docs/decisions/validation.md)。
- 路线图按完整客户访问序列识别共同路线。灰色虚线和空心圆表示两种方案共有的 3 条路线，每条有一个方向箭头。黑色实线表示各自的独有路线，逐段标出方向，含出发和回仓。左图 IR 使用 6 辆车，3 条独有路线用实心圆标注客户。右图独立端使用 5 辆车，2 条独有路线用实心菱形标注客户。左右图分别有 16 和 15 个实线箭头，加上 6 个灰色箭头，共 37 个。见 [调参区路线](../../results/published/exact/tune/runs.csv) 与 [独有路线逐车值](../../docs/decisions/validation.md)。
- 数字是客户编号，交叉点不表示停靠。仓库用方块表示，仓库和客户均有白色描边或白底外圈。两图固定相同坐标范围，关闭自动缩放，使用 `set_aspect("equal", adjustable="box")`，排版时保留 `keepaspectratio`。标尺和总距离采用同一单位，1 u 为一个坐标单位，标尺长 10 u。各段欧氏距离分别四舍五入取整后累加，两种方案均为 584 u。仅微调左图 8、右图 10 与 25 的文字位置，节点坐标保持原值。

### 输出与软件

本组面向中文 A4 论文，图题、图例、坐标轴说明和图注统一使用中文。保留算法缩写 IR，分图标记 (a) 等以及单位符号 u。图宽 160 mm，图高依次为 60、71、94 mm。采用 Matplotlib 3.11.2 的 Agg 后端、白底矢量 PDF 和嵌入的 TrueType 字体。文字和主数据线均为纯黑。共同路线、时限和间隙连接线使用深灰色 `#666666`，水平参考线使用浅灰色 `#D9D9D9`。图 1 以实线和实心圆表示 IR，以虚线和空心方框表示独立端。[输出清单](exact/r1g3_manifest.json) 记录输入、绘图代码、三张图及八份表格片段的 SHA-256，以及字体、版本、尺寸和色值。

执行 `make report-study` 直接使用已嵌入字形的定稿图。只有重新绘制时才需要本机中文字体。本次使用 DejaVu Sans 排印数字和拉丁字母，用 Heiti SC 排印中文。`make study-figures` 也支持 Noto Sans SC、文泉驿正黑等简体中文字体。找不到受支持的中文字体或遇到缺字会中止制图。更换字体后请复核分图标题、图例和坐标标签的留白。

使用 Scientific Agent Skills 的 `scientific-visualization` 与 `matplotlib` 流程。用 `palette_audit.py` 检查白底对比度，黑色文字和主数据线为 21∶1，深灰色线为 5.742∶1。黑色与深灰色的亮度差为 43.192（CIE L*）。用 `image_metadata.py` 和 PDF 对象检查确认三图尺寸、字体嵌入和无位图图层，并检查整页渲染。这些检查只辅助人工阅读，不构成期刊或无障碍认证。

绘图方法参考 Kassis, T., Agarwal, V., He, Y., Patel, D., & Brueckner, A. M. (2026). [Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents](https://arxiv.org/abs/2609.00065). arXiv:2609.00065，核对版本为 2026-09-02 的 v2。

## R1G3 LNS

| 表格 | 批次及归档 |
| --- | --- |
| `r1g3_tuning_candidates.tex`、`r1g3_tuning_bootstrap.tex` | `lns-r1g3-tune-1w-shared-init-20261217-131954`，[调参](../../results/published/tuning/lns/r1g3-shared-init/) |
| `r1g3_independent_test.tex` | `lns-r1g3-test-1w-shared-init-20261217-131954`，[独立测试](../../results/published/lns/test-shared-init/) |
| `r1g3_destroy_ablation.tex` | `lns-r1g3-ablation-1w-shared-init-20261217-131954`，[移除策略消融](../../results/published/ablations/lns/destroy-shared-init/) |

批次以 `fdd01f1` 为工作区基准，各归档的 `run_meta.json` 记录实际运行源码指纹。定稿表格位于 [LNS 表格目录](../src/tables/lns/)。从仓库根目录复核并生成表格。

```bash
python -m vrptw.analysis.lns_report \
  --batch-dir results/published/tuning/lns/r1g3-shared-init \
  --test-dir results/published/lns/test-shared-init \
  --ablation-dir results/published/ablations/lns/destroy-shared-init \
  --sensitivity-csv report/build/lns/lns-bootstrap-sensitivity.csv
```

图表须列出对应数据版本、批次编号、源码提交和重现命令。不得使用其他数据版本的示例图作为正式实验结果。

## 蚁群算法章节（R1G3）

课程总稿的搜索过程图使用彩色矢量 PDF，并以不同线型区分三种配置。图名按内容固定，图号由整篇报告自动编排。表格在章节源文件中直接排版。调参求解提交为 `fb37af9` 和 `60a4d68`，归档脚本为 `1c580b2`，冻结选择为 `ef28588`。独立验证与消融的求解提交为 `0b8ba25`。两次实验的环境和工作区状态以各批次元数据为准。

| 图件 | 数据来源与定位 |
|---|---|
| `flow.pdf` | 依据 `src/vrptw/solvers/aco/` 中的求解、构造与更新逻辑绘制。可编辑源文件为 `aco/flow.tex`。 |
| `route.pdf` | 独立验证批次 `20261221_005409_996642_validation_R1G3TEST010001A01`，IB、种子 42。路线取自逐次记录，坐标、起止时间和距离矩阵取自该算例 JSON。 |
| `screening.pdf` | 调参第一阶段 50 个有效批次，使用 `figures/02_main_effects.csv` 和 `summary/parameter_results.csv`。 |
| `progression.pdf` | 由调参归档 summary/parameter_results.csv 的三个阶段排名及 summary/selection.json 生成。配置名后缀沿用初筛组内名次，初筛列只展示进入复筛的 12 组配置。 |
| `finalists.pdf` | 调参第三阶段 50 个有效批次，使用 `stage_3/ranking.csv` 和 `figures/06_convergence.csv`。 |
| `validation.pdf` | 验证分区 80 个批次的 `summary/comparison.csv` 和 `summary/instance_summary.csv`。最优值来自 `results/published/exact/test/` 的已证最优记录。 |
| `ablation.pdf` | 消融分区 80 个批次的 `figures/11_convergence.csv`。以每个完整轮次末的历史最短距离为准。 |
| `budgets.pdf` | 验证与消融的 `summary/pairs.csv` 按规模、算例编号及共同种子 42、43、44 配对。两个条件均以 IB 为基线计算 MMAS 的改善率，再按算例平均。 |

正式来源分别为[调参](../../results/published/tuning/aco/)、[独立验证](../../results/published/aco/)和[消融](../../results/published/ablations/aco/)。完整批次号、替换关系和指纹见[调参凭据](../../results/published/tuning/aco/provenance/replacement_manifest.json)与[测试凭据](../../results/published/aco/provenance/replacement_manifest.json)。已入稿的 PDF 可直接编译。

参阅[复核指南](../../results/published/aco/README.md)安装依赖。从仓库根目录执行以下命令，七张中文统计图（含补充材料中的初筛及晋级图）写入 `results/reproduced/aco/figures/`，已入稿的 PDF 和发布文件保持原样。请安装苹方、微软雅黑或 Noto Sans CJK SC 等中文字体。

```bash
python -m scripts.verify_aco_results --reproduce
```

重绘课程总稿的图 4 时，另运行 `PYTHONPATH=src python report/verification/convergence.py report/figures/aco/ablation.pdf`。该图保留四种规模的均值曲线，并在子图（e）逐轮比较 100 客户组的两种配置。

流程图在 `report/figures/aco/` 目录用 `xelatex -halt-on-error flow.tex` 单独编译。
