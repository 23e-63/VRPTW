# VRPTW 四人协作研究项目 · R1G3

本项目面向 **带时间窗车辆路径问题（VRPTW）**，在统一问题定义、统一数值口径、独立路线校验与可追溯实验日志框架下，对比 4 类求解算法（精确算法 / 确定性启发式 / 蚁群算法 ACO / 大邻域搜索 LNS）在 4 档规模（10、25、50、100 客户）下的表现，并完成各自的对照实验与模块化中文 LaTeX 研究报告。

> 仓库总体 CodeOwner：[@23e-63](https://github.com/23e-63)

## 课程论文与源码

[四类算法比较总稿（22 页）](report/course/带时间窗车辆路径问题（VRPTW）多算法对比研究.pdf) · [精确求解专项稿（13 页）](report/course/VRPTW-exact.pdf) · [独立编译用 LaTeX 源码](report/course/带时间窗车辆路径问题（VRPTW）多算法对比研究_LaTeX源码.zip) · [完整论文交付包](report/course/带时间窗车辆路径问题（VRPTW）多算法对比研究_完整交付.zip)

总稿由封面、摘要、目录、八章正文和参考文献组成。正文第 3 页用 10 客户算例演算配送方案，第 3 章给出整数路线搜索流程图和四种算法的伪代码，第 4 章推导复杂性，第 5 章说明数据来源与生成方法。正文第 13 页的表 7 和图 2 汇总 80 个独立测试算例的结果。第 15 页对照同一算例的两套路线，第 17 页比较蚁群算法的搜索过程，第 18 页给出结论与成员分工。

- 在仓库根目录运行 `make report` 和 `make report-study` 可分别编译两份论文。单独下载 LaTeX 源码包后，也可在解压目录运行 `make all`，无需运行求解器。
- [论文源文件](report/src/) · [四类求解器](src/vrptw/solvers/) · [实验归档](results/published/) · [表格及路线核验脚本](report/verification/)
- [修订记录与 LNS 调参得分](report/course/review.md) · [数据与图表复核说明](report/复核说明.md) · [下载文件校验值](report/course/SHA256SUMS)

## 团队分工总览

| 成员 | 算法包 | 对照实验 | 公共任务 | 报告模块（`report/`） |
| :--- | :--- | :--- | :--- | :--- |
| **[@23e-63](https://github.com/23e-63)** | `src/vrptw/solvers/exact/`（精确求解） | `experiment/study.py`（CP-SAT 四档交叉验证） | `data/reference/`（参考路线与精度审核）、仓库 CodeOwner | 公共主控与问题建模（`main.tex`、`00/01/06/07`）+ `02_exact.tex` & `figures/exact/` |
| **[@yummyGiveEnergy](https://github.com/yummyGiveEnergy)** | `src/vrptw/solvers/heuristic/`（最便宜可行插入 + Relocate、2-opt、Swap） | `analysis/insertion_vs_ls.py`（从主实验日志直接取数对比纯插入 vs +LS） | `core/{data_loader,distance}.py`、`solvers/initial_solution.py`、`analysis/tables.py` | `03_heuristic.tex` & `figures/heuristic/` |
| **[@Hub-LTXdev](https://github.com/Hub-LTXdev)** | `src/vrptw/solvers/aco/`（每轮 10 只蚂蚁，MMAS 蒸发率 0.1，IB 蒸发率 0.2） | `configs/aco_evaluation.json`（固定信息素、IB 与 MMAS） | `solvers/{base,registry}.py`、`experiment/{runner,logger}.py`、`analysis/plots.py`、`cli.py` | `04_aco.tex` & `figures/aco/` |
| **[@Tr1kz7](https://github.com/Tr1kz7)** | `src/vrptw/solvers/lns/`（~10% 交替破坏 + 最紧张优先修复） | `configs/ablations/lns_destroy.yaml`（交替移除 vs 纯随机移除） | `core/validator.py`、`experiment/audit.py`（独立路线校验与离线复核） | `05_lns.tex` & `figures/lns/` |

详细分工与合入责任见 [docs/division_of_labor.md](docs/division_of_labor.md) 与 [.github/CODEOWNERS](.github/CODEOWNERS)，统一接口与实验契约见 [docs/interface_spec.md](docs/interface_spec.md)，报告编写与独立编译说明见 [report/src/README.md](report/src/README.md)。

## R1G3 精确求解成果

[执行报告](docs/execution.md) · [144 组逐例对照](results/published/exact/paired.csv) · [三组完整日志与复核方法](results/published/exact/) · [反向证据检查](docs/decisions/validation.md)

自研整数路线搜索在 80 例独立测试上全部证优。独立端先用 Routing 求解，再由 CP-SAT 搜索和证明，共证优 40 例，另有 2 例同距但未独立证优。50 例调参图双方均证优。14 道完整标准题按本项目的目标和精度有 8 道证优，另 6 道保留上下界。三次计时异常均保留首次记录，另提供 [敏感性分析](docs/decisions/validation.md)。

[累计证优时间](report/figures/exact/r1g3_proofs.pdf) · [限时解的实际距离差](report/figures/exact/r1g3_gaps.pdf) · [同一最短距离的两组路线](report/figures/exact/r1g3_equal_cost.pdf) · [制图说明与软件](report/figures/README.md)

## 精确求解专项

见 [数学模型、算法选择与运行指南](docs/exact.md)。自研端使用整数定价与精确集合划分，独立端在同一时限内使用 OR-Tools Routing 和 CP-SAT 弧模型。需要能编译 C++17 和 `__uint128_t` 的 Clang 或 GCC。`exact_dp` 是保留的接口名称。正式批次采用 [固定顺序](configs/exact_order.csv) 和 [算法锁](configs/exact_lock.json)，不得用旧批跑入口额外择优。

## ACO 实验

从仓库根目录安装 `python -m pip install -e ".[analysis,dev,freeze]"` 后，执行 `python -m scripts.verify_aco_results` 即可复核调参、独立验证和消融的 310 批结果。加 `--reproduce` 导出表格与图。两种用法均不调用求解器，结果写入 `results/reproduced/aco/`。

[macOS、Linux 与 Windows 复核指南](results/published/aco/README.md) · [调参与验证设计](configs/tuning/README.md) · [JSON 搜索配置](configs/tuning/aco_search.json)

## 当前数据与运行入口

实验单位为一张地图。R1G3 含 50 个 25 客户调参实例、80 个分层独立测试实例和 14 个原始百客辅助实例。随机组固定窗宽 60、服务 10、容量 100、最多 25 车。只最小化逐弧取整的总距离。车数另报。标准组保留原始参数。

|需要查找的内容|入口|
|---|---|
|生成公式、来源、校验、封存和复现|[数据说明](data/README.md) · [协议](configs/protocol.json) · [冻结清单](data/SHA256SUMS)|
|分区及逐例身份|[索引](data/dataset.yaml) · [144 条记录](data/manifest.csv) · [参考路线重算](data/reference/upper_bounds.csv)|
|版本变化和容量预试|[迁移记录](docs/decisions/migration.md) · [容量对照](docs/decisions/capacity.csv) · [设计取舍](docs/decisions/selection.md)|
|输入与可行性检查|[生成器](src/vrptw/datasets/) · [读取与转换](src/vrptw/core/data_loader.py) · [校验](src/vrptw/core/validator.py)|
|团队实验框架|[接口](docs/interface_spec.md) · [调参配置](configs/tuning/) · [发布约定](results/published/README.md)|

### 从仓库根目录复核

用 `.python-version` 指定的 Python 3.13.18 创建虚拟环境。正式制样的依赖由 `configs/protocol.json` 锁定。以下命令无需联网读取数据。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[analysis,dev,freeze]' 'ortools==9.15.6755' 'numpy==2.5.5' 'PyYAML==6.0.4'
make verify-data
make prepare-data
make check
```

安装依赖可能需要联网。复核会检查 SHA-256、原始文件与参考路线、重建后的 XML 和 JSON、分区及见证。预处理只补齐缺失且与登记指纹一致的 JSON，发生内容漂移时停止。批量实验、调参和绘图不会在数据校验中启动。

R1G3 的 80 张独立测试图已公开。`make verify-data` 核验调参、测试和标准分区的全部 144 例，并从公开子流复核样本。

## 确定性启发式实验

正式调参遵循 [团队模板](configs/tuning/heuristic.yaml)。两种算子顺序在同一批 50 张 25 客户地图上各运行一次，种子为 142，每例墙钟预算为 60 秒。选优基于地图配对胜分、10,000 次重抽的当选比例和相对默认配置的可行率。正式结果与锁定参数见 [R1G3 算子顺序对照](results/published/tuning/heuristic/r1g3_operator_order/)。

```sh
vrptw-run-batch --config configs/tuning/heuristic.yaml --batch-id heuristic_tune_replay
vrptw-validate --batch-dir results/tuning/heuristic_tune_replay
python -m vrptw.experiment.heuristic_tuning --official-batch results/tuning/heuristic_tune_replay --output results/tuning/heuristic_tune_replay/analysis
```

探索性调参扩展到算子顺序、移动选择策略和接受移动数上限。数值参数对暂时舍弃区间的中点补测，完整配置去重。此前的 17 套配置、850 次求解保存在本地。复现时用以下命令生成新批次，包括统一日志、逐次 CSV、区间与补测记录、重抽记录及两张 PNG。

```sh
python -m vrptw.experiment.heuristic_tuning --output results/tuning/heuristic_exploratory_replay
python -m vrptw.analysis.heuristic_tuning_plots --batch-dir results/tuning/heuristic_exploratory_replay --output-dir results/tuning/heuristic_exploratory_replay/figures
```

独立测试使用冻结的正式参数。80 张测试图的初解、终解及配对统计见 [独立测试归档](results/published/heuristic/r1g3_independent_test/)。纯插入与局部搜索的对照从同一条 `runs.jsonl` 记录提取初解快照和最终解。

当前源码重跑时，使用上一步生成的新锁。历史锁的重跑方式见独立测试归档。

```sh
python -m vrptw.experiment.heuristic_tuning --locked-test results/tuning/heuristic_tune_replay/analysis/selected.json --output results/heuristic_test_replay
vrptw-validate --batch-dir results/heuristic_test_replay
python -m vrptw.analysis.insertion_vs_ls --batch-dir results/heuristic_test_replay --output-dir results/heuristic_test_replay/analysis
```

### 复核已公布的结果

在 [R1G3 精确结果发布版本](https://github.com/23e-63/VRPTW/tree/ab71afcc16ca35ae88740c7f69077c6ac6efe3d6) 的仓库根目录运行以下命令。该版本包含历史锁所登记的源码和已发布数据。

```sh
make study-audit
make study-review
make report-study
```

第一步逐份重读输入、日志和证据，重验完整路线、每个改进点和证明，固定全部弧检查模型的接受情况。第二步复算按图统计，另从 XML 反向检查两端路线及已报自研下界。两步均不改变批次或重复正式求解。最后一步使用已有图表，以 LuaLaTeX、BibTeX 和 latexmk 在 `output/pdf/R1G3-exact.pdf` 生成专项报告。报告源为 [study.tex](report/src/study.tex)，可独立于总稿编译。重新绘图时按 [来源登记](report/figures/README.md) 操作。
