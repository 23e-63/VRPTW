# VRPTW 四人协作研究项目

本项目面向 **带时间窗车辆路径问题（VRPTW）**，在统一问题定义、统一数值口径、独立路线校验与可追溯实验日志框架下，对比 4 类求解算法（精确算法优化 DP / 确定性启发式 / 蚁群算法 ACO / 大邻域搜索 LNS）在 4 档规模（10、25、50、100 客户）下的表现，并完成各自的对照实验与模块化中文 LaTeX 研究报告。

> 仓库总体 CodeOwner：[@23e-63](https://github.com/23e-63)

## 团队分工总览

| 成员 | 算法包 | 对照实验 | 公共任务 | 报告模块（`report/`） |
| :--- | :--- | :--- | :--- | :--- |
| **[@23e-63](https://github.com/23e-63)** | `src/vrptw/solvers/exact/`（优化 DP 四档规模） | `experiment/exact_verification.py`（CP-SAT 四档交叉验证） | `data/reference/`（最优值基准与精度审核）、仓库 CodeOwner | 公共主控与问题建模（`main.tex`、`00/01/06/07`）+ `02_exact.tex` & `figures/exact/` |
| **[@yummyGiveEnergy](https://github.com/yummyGiveEnergy)** | `src/vrptw/solvers/heuristic/`（最便宜可行插入 + 2-opt/relocate/swap） | `analysis/insertion_vs_ls.py`（从主实验日志直接取数对比纯插入 vs +LS） | `core/{data_loader,distance}.py`、`solvers/initial_solution.py`、`analysis/tables.py` | `03_heuristic.tex` & `figures/heuristic/` |
| **[@Hub-LTXdev](https://github.com/Hub-LTXdev)** | `src/vrptw/solvers/aco/`（10 蚂蚁、0.2 蒸发、最优强化） | `configs/ablations/aco_pheromone.yaml`（正常更新 vs 固定等量信息素） | `solvers/{base,registry}.py`、`experiment/{runner,logger}.py`、`analysis/plots.py`、`cli.py` | `04_aco.tex` & `figures/aco/` |
| **[@Tr1kz7](https://github.com/Tr1kz7)** | `src/vrptw/solvers/lns/`（~10% 交替破坏 + 最紧张优先修复） | `configs/ablations/lns_destroy.yaml`（交替移除 vs 纯随机移除） | `core/validator.py`、`experiment/audit.py`（独立路线校验与离线复核） | `05_lns.tex` & `figures/lns/` |

详细分工与合入责任见 [docs/division_of_labor.md](docs/division_of_labor.md) 与 [.github/CODEOWNERS](.github/CODEOWNERS)，统一接口与实验契约见 [docs/interface_spec.md](docs/interface_spec.md)，报告编写与独立编译说明见 [report/src/README.md](report/src/README.md)。

## 环境安装

项目要求 **Python 3.11+**（见 `.python-version`）：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[analysis,dev]"
# 团队定版依赖后建议生成锁文件（如 uv lock 或 pip freeze > requirements.lock）
```

若仅运行求解与校验、不需要绘图/表格分析，可仅安装核心依赖：

```bash
pip install -e .
```

## 精确算法

主基准的精确算法为 `exact_dp`。独立核验器 `exact_cpsat` 位于
[主配置](configs/main_benchmark.yaml) 的 `exact_verifier`，只在核验时运行。
`make verify-exact` 可单独运行，无须其他三种算法就绪。

10 客户使用精确标签枚举与集合划分 DP。25、50、100 客户使用 GLOP 对偶下界、
C++ 路径定价和集合划分 DP。需安装支持 C++17 与 128 位整数的 Clang 或 GCC，
默认运行 `c++`，可用 `CXX` 指定编译器。批跑会在临时目录编译一次，编译时间不计入求解时间。
大规模路径搜索针对本库 Solomon C1 参数设计，详见[接口说明](docs/interface_spec.md)。

每次运行产生独立的 `results/<batch_id>/`。在 `exact_check.csv` 中按算例和规模读取两方的整数目标、
下界、耗时、车辆数和核验结果。`passed=True` 要求双方证优，目标值与下界相等且路线均通过校验。
预算耗尽时保留已找到的可行解，未证优的记录不通过交叉核验。结果不写回求解器。
核验命令会在复核失败时返回非零退出码。

[四档最优距离表](data/reference/c1_exact_objectives.csv) 按 `instance_id` 和 `scale` 给出
36 项已交叉核验的整数目标。此表供回归测试和其他算法计算相对偏差使用。
求解器不读取该表。若更改输入或量化规则，须重新证明最优后再更新参考值。

[专项性能实验](docs/exact_performance.md) 独立于主实验。`make exact-performance` 在单线程下
固定种子 42，每例每个求解器重复 5 次，输出 `scale_summary.csv`、`instance_summary.csv`
和带 DP 内部指标的 `paired_timings.csv`。另对 11–13 客户前缀运行基础 DP 与优化 DP，
结果写入 `prefix_*.csv`，不计入四档统计。两组耗时比均以项目 DP 耗时为分母。

## R1G3 确定性启发式调参

调参使用新版 `tune` 分区的 50 张 25 客户随机地图。程序检查分区清单和逐例 JSON 的 SHA-256，用种子 142 打乱一次地图顺序，所有配置按这个顺序各跑一遍。每例预算 60 秒。共享初解仍使用最便宜可行插入，调参改变局部搜索的算子顺序、移动选择方式和接受移动数上限。

在当前分支的仓库根目录安装 `.[analysis]` 后运行。R1G3 数据位于 [`main` 的 `data/`](https://github.com/23e-63/VRPTW/tree/main/data)。将 `$dataset` 改为下载后的清单路径。如果 R1G3 已放在本项目的 `data/`，可省略 `--dataset`。`--output` 使用新目录。

```powershell
py -3.12 -m pip install -e ".[analysis]"
$dataset = 'C:\path\to\VRPTW-R1G3\data\dataset.yaml'
py -3.12 -m vrptw.experiment.heuristic_tuning --dataset $dataset --output results/heuristic_tuning_r1g3_new
```

配置文件 `configs/heuristic_tuning_r1g3.yaml` 给出调参顺序和候选值。类别参数逐项枚举。数值参数在离散网格的三等分点上比较，再补测暂时舍弃区间的中点。补测胜出时转入该区间。搜索停止后，从已评估值中选优。完整配置只运行一次。

配对比较给较短且可行的解一分，等距或双方都失败各半分。相同逐例结果的完整配置共用一个评分和重抽代表，代表取最先评估的配置。非默认配置须同时满足总体可行率至少与默认相同，以及在 10,000 次地图重抽中至少 70% 当选。最终配置写入 `selected.json`。

本次调参评估了 17 套配置，共 850 次求解。最终选用 Swap → 2-opt → Relocate，在首个可改善的邻域内选距离降幅最大的移动，接受移动数不设上限。调参集上，选定配置在地图重抽中的当选率为 94.81%，平均总距离从 535.40 降至 524.50。逐图比较为 28 胜、6 平、16 负。

- `runs.csv` 保留逐次结果、初解和最终路线。`candidate_summary.csv` 汇总可行率、距离、耗时及相对默认配置的配对胜负。
- `evaluations.csv`、`search_steps.csv`、`coordinate_scores.csv` 保留候选取值、区间、补测和逐参数选择。
- `selection.csv`、`selection_map_points.csv`、`bootstrap_draws.csv` 保留最终选优的逐图积分与重抽记录。重抽次数向量的列顺序等于 `runs.csv` 中默认配置的地图顺序。
- `parameter_search.png` 和 `paired_comparison.png` 分别展示参数搜索与默认配置和选定配置的对照。`paired_comparison.csv` 给出逐图配对差值与耗时。

已有调参批次时，可以单独运行画图程序。将 `<tuning_batch>` 换成已完成的批次目录名。

```powershell
py -3.12 src/vrptw/analysis/heuristic_tuning_plots.py --batch-dir 'results/<tuning_batch>' --output-dir 'results/<tuning_batch>/figures'
```

独立测试只读取锁定后的配置。测试分区尚无公开 JSON 时，批次保存 `test_status.json`。待测试原文发布后执行以下命令，将 `<tuning_batch>` 换成已完成的调参批次目录名。

```powershell
py -3.12 -m vrptw.experiment.heuristic_tuning --dataset $dataset --test-selection 'results/<tuning_batch>/selected.json' --output results/heuristic_r1g3_holdout
```

## 常用命令

确定性启发式专项实验沿用主实验的启发式参数，使用同一批跑器和日志格式。四档规模各含 9 个实例，每例固定种子 42 重复 5 次。安装 `.[analysis]` 后，可在仓库根目录使用以下命令复现。将 `<batch_id>` 替换为批跑命令打印的目录名。

```bash
vrptw-run-batch --config configs/heuristic_performance.yaml
vrptw-validate --batch-dir results/<batch_id>
vrptw-extract-insertion-vs-ls --batch-dir results/<batch_id> --output results/<batch_id>/insertion_vs_ls.csv
python -m vrptw.analysis.heuristic_performance --batch-dir results/<batch_id>
```

`insertion_vs_ls.csv` 保留逐次的配对记录。`instance_summary.csv` 给出每例 5 次计时的均值和样本标准差，`scale_summary.csv` 给出按规模汇总的距离、耗时和相对最优参考差距。制图脚本将图写入该批次的 `figures/`。

所有命令均在仓库根目录执行，统一通过安装包注册的 `vrptw-*` CLI 或 `Makefile` 调用：

```bash
# 1. 生成预处理后的四档标准化算例（10/25/50/100）
make prepare-data
# 或: vrptw-prepare-data --dataset data/dataset.yaml

# 2. 单独跑四档优化 DP
make run-exact
# 四档优化 DP 与 CP-SAT 交叉核验，含预处理和离线复核
make verify-exact
# 仅核对 n=10
make verify-n10
# 专项性能实验：四档各重复 5 次，另做 11–13 客户前缀的 DP 实现对照
make exact-performance

# 3. 运行主实验或对照实验批次（完成后会打印新生成的 BATCH_DIR 路径）
make run-main
make run-ablations

# 4. 对指定实验批次做离线独立复核（存在非法路线/目标不符时返回非零退出码）
make validate BATCH_DIR=results/<batch_id>

# 5. 通用结果汇总与收敛曲线绘制（适用于主实验及任意消融批次）
make analyze BATCH_DIR=results/<batch_id>

# 6. 仅针对主实验批次提取纯插入 vs +LS 对比表
make extract-insertion-vs-ls BATCH_DIR=results/<main_batch_id>

# 7. 静态检查 + 契约层类型检查 + 单元测试
make check

# 8. 编译完整中文 LaTeX 研究报告，或单独预览个人算法模块
make report
make report-module MODULE=exact      # 可选：exact | heuristic | aco | lns | problem_model | benchmark
make report-clean
```

## 目录导航

- `docs/`：团队分工与 P0 接口/实验契约文档
- `data/`：`raw/` 原始只读算例、`processed/{n10,n25,n50,n100}/` 预处理算例、`dataset.yaml` 数据清单、`reference/` 最优参考值
- `configs/`：主实验与参数化对照实验配置
- `src/vrptw/`：核心代码包，严格保持单向依赖 `cli -> experiment / analysis -> solvers -> core`
- `tests/`：公共夹具 `conftest.py`、`fixtures/` 与全模块单元测试/端到端烟测
- `results/`：按 `<batch_id>` 隔离的实验产物（含 `run_meta.json`、`runs.jsonl`、`traces.jsonl`、`figures/`；已加入 `.gitignore`）
- `report/`：模块化中文 LaTeX 研究报告源码（`src/main.tex`、`src/preamble.tex`、`src/sections/`、`src/tables/`）与按模块分类的来源可追溯定稿图（`figures/{common,exact,heuristic,aco,lns}/`）
