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

[正式精确算法结果](results/published/exact/) 提供 360 次求解记录、920 条轨迹、核验表和高清图集。可直接执行 `make validate BATCH_DIR=results/published/exact` 离线复核。

[专项性能实验](docs/exact_performance.md) 独立于主实验。`make exact-performance` 在单线程下
固定种子 42，每例每个求解器重复 5 次，输出 `scale_summary.csv`、`instance_summary.csv`
和带 DP 内部指标的 `paired_timings.csv`。另对 11–13 客户前缀运行基础 DP 与优化 DP，
结果写入 `prefix_*.csv`，不计入四档统计。两组耗时比均以项目 DP 耗时为分母。

## 正式结果与超参数调优

[正式结果目录](results/published/) 随 Git 分发，区分四种算法、主基准、消融和调参。普通批次与探索性调参留在本地，避免将试跑数据混入正式统计。算法代码、论文定稿图和表格继续使用现有目录。

[调参示例](configs/tuning/) 通过 `make tune ALGORITHM=exact_dp` 比较定价迭代上限。请先准备数据。该命令沿用批跑器，在 `results/tuning/` 新建批次，不修改主实验配置。其他三个调参配置是模板，需相应求解器实现后使用。

## 常用命令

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
- `configs/` 保存主实验、精确算法专项、消融实验和超参数调优配置。
- `src/vrptw/`：核心代码包，严格保持单向依赖 `cli -> experiment / analysis -> solvers -> core`
- `tests/`：公共夹具 `conftest.py`、`fixtures/` 与全模块单元测试/端到端烟测
- `results/` 按批次保存本地输出，仅跟踪 [published/](results/published/) 中选定的正式成果及目录占位文件。
- `report/`：模块化中文 LaTeX 研究报告源码（`src/main.tex`、`src/preamble.tex`、`src/sections/`、`src/tables/`）与按模块分类的来源可追溯定稿图（`figures/{common,exact,heuristic,aco,lns}/`）
