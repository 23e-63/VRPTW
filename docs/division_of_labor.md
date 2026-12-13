# VRPTW 团队分工与协作约定

四位成员各自设计一种算法、完成一组对照与对应中文 LaTeX 报告模块，并负责一项公共任务。
文件与目录均采用纯语义命名（不含个人编号），成员归属统一由本文档与 `.github/CODEOWNERS` 维护；仓库总体 CodeOwner 为 **@23e-63**。

## 一、成员职责明细

### @23e-63 · 精确算法（兼项目统筹 / CodeOwner）
- **算法任务**：四档规模（10、25、50、100）统一使用优化 DP，负责单车标签、定价下界和集合划分。
- **对照 / 核验任务**：使用 CP-SAT 独立核对四档最优值。CLI（`vrptw-verify-exact` 和 `vrptw-verify-exact-n10`）与单测共用 `src/vrptw/experiment/exact_verification.py`。
- **公共协助与统筹**：维护 `data/reference/` 最优基准真值，审核数值量化精度与 `SolveResult` 最优性/界字段；担任全局 CodeOwner 并统筹 LaTeX 报告主控文件、问题描述与统一数学建模及最终整合。
- **核心负责路径**：
  - `src/vrptw/solvers/exact/`（`optimized_dp.py`、`pricing.py`、`routes.cpp`、`cp_sat.py` 等）
  - `src/vrptw/experiment/exact_verification.py`
  - `data/reference/`
  - `tests/test_exact.py` 和 `tests/test_exact_n10.py`
  - `report/src/{main.tex, preamble.tex, references.bib, README.md}`
  - `report/src/sections/{00_abstract_intro.tex, 01_problem_model.tex, 02_exact.tex, 06_benchmark.tex, 07_conclusion.tex}`
  - `report/figures/{common/, exact/, README.md}`、`report/src/tables/{common/, exact/}`

### @yummyGiveEnergy · 确定性启发式
- **算法任务**：先用最便宜可行插入构造路线，再用路线内 2-opt、客户跨路线移动（relocate）和交换（swap）改进。
- **对照任务**：对比纯插入与加局部搜索后的距离和耗时，**直接从主实验日志取数**（核心逻辑在 `src/vrptw/analysis/insertion_vs_ls.py`，入口 `vrptw-extract-insertion-vs-ls`）。
- **公共任务**：负责公共数据读取与预处理（`vrptw-prepare-data`）、距离矩阵计算、唯一初解构造接口（供 `@yummyGiveEnergy` 与 `@Tr1kz7` 共用）及结果汇总表生成（`vrptw-summarize`）。
- **核心负责路径**：
  - `data/dataset.yaml`、`data/processed/`
  - `src/vrptw/core/{data_loader.py, distance.py}`
  - `src/vrptw/solvers/initial_solution.py`
  - `src/vrptw/solvers/heuristic/`（`local_search.py`、`greedy_ls.py`）
  - `src/vrptw/analysis/{insertion_vs_ls.py, tables.py}`
  - `tests/test_data_and_init.py`、`tests/test_heuristic_ls.py`
  - `report/src/sections/03_heuristic.tex`、`report/figures/heuristic/`、`report/src/tables/heuristic/`

### @Hub-LTXdev · 蚁群算法（ACO）
- **算法任务**：每轮用 10 只蚂蚁构造路线，根据距离和信息素抽样选择可行客户，按 `0.2` 蒸发率更新信息素并强化本轮最好路线。
- **对照任务**：对比正常更新信息素与固定等量信息素，保留相同的距离偏好、种子、候选规则与计算预算（`configs/ablations/aco_pheromone.yaml`）。
- **公共任务**：负责求解器协议与注册表、统一 CLI（`vrptw-run-batch` 等）、批跑调度与单调时钟计时、最优解随时间变化轨迹日志与收敛曲线绘制（`vrptw-plot-convergence`）。
- **核心负责路径**：
  - `src/vrptw/cli.py`、`Makefile`
  - `src/vrptw/solvers/{base.py, registry.py}`
  - `src/vrptw/solvers/aco/`（`pheromone.py`、`aco_solver.py`）
  - `src/vrptw/experiment/{runner.py, logger.py}`
  - `src/vrptw/analysis/plots.py`
  - `configs/main_benchmark.yaml`、`configs/ablations/aco_pheromone.yaml`
  - `tests/test_aco.py`、`tests/test_experiment_logger.py`
  - `report/src/sections/04_aco.tex`、`report/figures/aco/`、`report/src/tables/aco/`

### @Tr1kz7 · 大邻域搜索（LNS）
- **算法任务**：从 `@yummyGiveEnergy` 提供的可行初解出发，每轮移除约 `10%` 客户，交替使用随机移除和高距离贡献移除，再优先插回可行位置最紧张的客户。
- **对照任务**：对比交替移除与纯随机移除，保持移除数量、修复规则、平局规则和预算一致（`configs/ablations/lns_destroy.yaml`）。
- **公共任务**：负责独立路线校验器与批次离线复核（`vrptw-validate`，不依赖任何求解器内部状态与缓存）。
- **核心负责路径**：
  - `src/vrptw/core/validator.py`
  - `src/vrptw/experiment/audit.py`
  - `src/vrptw/solvers/lns/`（`destroy.py`、`repair.py`、`lns_solver.py`）
  - `configs/ablations/lns_destroy.yaml`
  - `tests/test_validator.py`、`tests/test_lns.py`、`tests/test_solvers_smoke.py`
  - `report/src/sections/05_lns.tex`、`report/figures/lns/`、`report/src/tables/lns/`

---

## 二、共享文件合入负责人（防止 Git 冲突）

并行开发前先合入一个小体积 **契约 PR** 锁定公共接口；后续对以下共享文件的修改遵循 `.github/CODEOWNERS` 审签（所有 PR 均由总体 CodeOwner `@23e-63` 参与把关）：

| 共享文件 | 主要维护人 | 审核协作者 |
| :--- | :--- | :--- |
| `docs/interface_spec.md`、`docs/division_of_labor.md` | `@23e-63`（全员共同确认） | `@yummyGiveEnergy` / `@Hub-LTXdev` / `@Tr1kz7` |
| `src/vrptw/core/schema.py` | `@yummyGiveEnergy` | `@23e-63`（最优性字段）、`@Tr1kz7`（路线/校验字段）、`@Hub-LTXdev`（日志字段） |
| `src/vrptw/solvers/{base,registry}.py` | `@Hub-LTXdev` | `@23e-63`（各算法通过注册表自注册，无需改 `runner.py`） |
| `src/vrptw/cli.py` & `Makefile` | `@Hub-LTXdev` | `@23e-63` |
| `data/dataset.yaml` & `data/processed/` | `@yummyGiveEnergy` | `@23e-63`（确认 `n=10` 与主实验一致；单测负责防漂移校验） |
| `configs/main_benchmark.yaml` | `@Hub-LTXdev` | `@23e-63` |
| `pyproject.toml` | `@Hub-LTXdev` | `@23e-63`（核心依赖与 `analysis`/`dev` 可选依赖保持分层） |
| `report/src/{main.tex, preamble.tex, references.bib}` 与公共章节 | `@23e-63` | 全员（按 `subfiles` 规范独立预览各模块，最终统一合入） |

---

### 调参与结果归档

各算法负责人维护对应的 `configs/tuning/<algorithm>.yaml` 与 `results/published/<module>/`。精确算法沿用求解器标识 `exact_dp` 和报告模块名 `exact`，其他三个模块名与求解器相同。调参和消融归档由相应算法负责人复核，跨算法汇总由四人共同确认。详细目录和发布流程见[正式实验结果](../results/published/)。

## 三、首个合入里程碑验收标准

在开始大规模四档实验前，团队先以 **1 个带紧时间窗、必须出两辆车的 10 客户夹具** 完成端到端联调验收：
1. `@23e-63` 的优化 DP 与 CP-SAT 通过 `experiment/exact_verification.py` 在同一数值口径下得到完全一致的最优值，且 `vrptw-verify-exact` 校验通过（退出码 `0`）；
2. `@Tr1kz7` 的 `validator.py` 独立复算两边路线均通过校验，且重算目标值一致；
3. `@Hub-LTXdev` 的 `vrptw-run-batch` 成功驱动 4 个求解器并写出可相互追溯的 `run_meta.json`、`runs.jsonl` 与 `traces.jsonl`，`vrptw-validate` 离线复核通过；
4. `@yummyGiveEnergy` 能通过 `vrptw-extract-insertion-vs-ls` 从 `runs.jsonl` 直接提取纯插入与 `+LS` 的距离、车数与耗时对比；
5. 四位成员均可运行 `make report-module MODULE=<module>` 单独编译预览各自报告模块，且 `make report` 整篇中文报告编译通过。
