# 报告入稿图表来源登记（`report/figures/`）

本目录仅存放最终入选研究报告或汇报材料的定稿图表（由 `results/<batch_id>/figures/` 经导出脚本或手工绘制/精选复制而来），按公共与四类算法模块分子目录隔离：

- `common/`（`@23e-63` 统筹）：问题示意图、四算法主基准横向对比与收敛曲线总图
- `exact/`（`@23e-63`）：CP-SAT 建模结构图、`n=10` 与 DP 核验相关图表
- `heuristic/`（`@yummyGiveEnergy`）：最便宜插入 / 2-opt / relocate / swap 示意图、纯插入 vs `+LS` 对照图
- `aco/`（`@Hub-LTXdev`）：ACO 流程图、正常信息素 vs 固定等量信息素消融图
- `lns/`（`@Tr1kz7`）：LNS 破坏修复示意图、交替移除 vs 纯随机移除消融图

> 在 LaTeX 中已通过 `\graphicspath{{../figures/}{../../figures/}}` 配置统一图片根目录，引用时直接写相对子路径，例如 `\includegraphics[width=0.85\linewidth]{aco/pheromone_ablation.pdf}`（整篇编译与单模块独立预览均可正常加载）。

每新增或替换一张入稿图，必须同步更新下表，确保报告中所有图表都能追溯到具体实验批次（`run_meta.json`）与生成命令：

| 模块 | 图表相对路径 | 负责人 | 来源 `batch_id` | Git Commit | 生成命令 / 脚本 | 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `common` | `common/fig_convergence_n50.pdf`（示例） | `@23e-63` / `@Hub-LTXdev` | `20261209_013000_main` | `<commit>` | `vrptw-plot-convergence --batch-dir results/...` | TODO：放入真实图表后替换 |
| `heuristic` | `heuristic/insertion_vs_ls.pdf` | `@yummyGiveEnergy` | `heuristic_performance_final_5x` | 源码 SHA-256 见 `run_meta.json` | `python -m vrptw.analysis.heuristic_performance --batch-dir results/heuristic_performance_final_5x` | 36 个实例，每例 5 次。图中的耗时采用累计墙钟时间。 |
| `exact` | `exact/method.pdf` | `@23e-63` | `20261212_041006_exact_reconciled` | `930017aced89`（工作区有修改） | `make exact-figures BATCH_DIR=results/20261212_041006_exact_reconciled` | 统一输入、DP 定价迭代与独立 CP-SAT 核验流程 |
| `exact` | `exact/timing.pdf` | `@23e-63` | `20261212_041006_exact_reconciled` | `930017aced89`（工作区有修改） | `make exact-figures BATCH_DIR=results/20261212_041006_exact_reconciled` | 均值折线、原始观测及箱线图（共 360 个点，纵坐标不抖动） |
| `exact` | `exact/ratios.pdf` | `@23e-63` | `20261212_041006_exact_reconciled` | `930017aced89`（工作区有修改） | `make exact-figures BATCH_DIR=results/20261212_041006_exact_reconciled` | 逐例 5 次耗时中位数之比，共用对数色标；含独立前缀对照 |
| `exact` | `exact/convergence.pdf` | `@23e-63` | `20261212_041006_exact_reconciled` | `930017aced89`（工作区有修改） | `make exact-figures BATCH_DIR=results/20261212_041006_exact_reconciled` | C104 首轮可行解轨迹，按原始运行 ID 关联 |
| `exact` | `exact/gaps.pdf` | `@23e-63` | `20261212_041006_exact_reconciled` | `930017aced89`（工作区有修改） | `make exact-figures BATCH_DIR=results/20261212_041006_exact_reconciled` | 独立 10 ms 预算试验，72 个单元格均保留 |
| `exact` | `exact/routes.pdf` | `@23e-63` | `20261212_041006_exact_reconciled` | `930017aced89`（工作区有修改） | `make exact-figures BATCH_DIR=results/20261212_041006_exact_reconciled` | C104 四档最优路线，DP 的 repeat_idx=0；箭头标示出发方向 |

## 精确算法图表的复现

`20261212_041006_exact_reconciled` 是汇总批次，保留原始运行 ID。原批次为 `20261212_030552_exact_performance`，100 客户 C107–C109 由 `20261212_041006_exact_retest` 整组替换。表中提交号为求解时的 Git 基线；实际源码摘要以两份原始 `run_meta.json` 为准，详见[专项实验记录](../../docs/exact_performance.md)。

激活虚拟环境，安装 `pip install -e ".[analysis]"` 并确保有中文字体（如黑体-简或 Noto Sans CJK SC）。已有完整批次时，无需重新求解：

```bash
BATCH_DIR=results/20261212_041006_exact_reconciled
vrptw-plot-exact --batch-dir "$BATCH_DIR"  # 仅在批次 figures/ 下生成 PDF、300 dpi PNG 和表格
make exact-figures BATCH_DIR="$BATCH_DIR"  # 重新生成并发布 PDF 与 TeX 至报告目录
make report-module MODULE=exact
```

批次未随 Git 分发时，可用 `make exact-performance` 生成新批次后替换上述路径，更新来源登记与正文中对应的实测描述。制图代码见 [exact_figures.py](../../src/vrptw/analysis/exact_figures.py)，从 `runs.jsonl`、`prefix_timings.csv`、`run_meta.json` 和原始输入的预处理文件生成。`report/src/tables/exact/` 下同批次的 `objectives.tex`、`timing.tex`、`pricing.tex` 分别给出最优距离、耗时与定价统计。

### 科研图表重绘与路线明细

本版按 K-Dense [scientific-visualization 1.4](https://github.com/K-Dense-AI/scientific-agent-skills/tree/06ce43d059369d7e1d7c3dad9f9df57c120f9368/skills/scientific-visualization) 的一般出版建议重绘，使用其 `palette_audit.py` 和 `image_metadata.py` 复核配色与交付文件。外部审查工具不是项目运行依赖。报告为中文 A4 稿件，不针对特定期刊。六幅图均使用同一汇总批次。正文版心宽 160 mm，路线总览宽 153.6 mm。

- 耗时图以秒为单位，在原始数据上计算均值和箱线统计；纵轴为以 10 为底的对数轴。散点仅在水平方向做确定性错位，所有观测（含离群值）均保留；不接受非正、非有限及缺失的耗时。两张热力图共用色标，1 表示等速。
- [路线绘制代码](../../src/vrptw/analysis/exact_routes.py) 另在批次 `figures/` 生成 `C104_atlas.pdf`、四个 `C104_NNN.pdf/.png` 和 `C104_routes.csv`。与主图共用每档第一轮 DP 解；每例按原始日志中的路线顺序编号，编号不跨规模对应。表内 0 代表车场，里程逐弧取整并含往返，载重为所服务客户需求之和。总览不显示编号，逐车明细在独立图中查看。


### 收敛与差距图的核验

[轨迹和差距读取模块](../../src/vrptw/analysis/exact_progress.py) 复核输入文件哈希、路线与距离。复现需保留批次中的 `traces.jsonl` 和 `short_budget.csv`。汇总批次中的原始运行 ID 含补测来源，不能仅按目录名拼接。

- `convergence.pdf` 与路线图共用 C104、种子 42、重复序号 0。纵轴为逐弧取整后的最短总距离，横轴将事件时间由秒换算为毫秒。每档单独标度，只在相邻改善事件之间延续当前值，保留首个解即为最优时的孤立点。全批次 360 条求解记录和 920 个事件均已复核。C104 的 100 客户档中，CP-SAT 较早找到最优路线，DP 较早完成证明。
- `gaps.pdf` 使用独立短预算试验，每个组合单次运行。用双边证优的整数距离作分母，差距为 `100 × (返回距离 − 最优距离) / 最优距离`。8 次证优、16 次未证优但距离相等、1 次差距为 2.14%，另 47 次未返回可行解。内部预算为 10 ms，58 次实测超过该值。短预算数据不参与常规计时统计。
- `timing.pdf` 的箱线图描述固定种子下的重复计时。前缀对照同时改变了算法与实现语言，无法据此分离单个算子的贡献。

### 制图软件参考

Kassis T, Agarwal V, He Y, Patel D, Brueckner A M. Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents. 2026. [arXiv:2609.00065](https://doi.org/10.48550/arXiv.2609.00065).
