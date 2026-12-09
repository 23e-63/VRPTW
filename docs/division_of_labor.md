# VRPTW 团队分工与协作约定

四位成员各自设计一种算法、完成一组对照，并负责一项公共任务。
文件与目录均采用纯语义命名（不含个人编号），成员归属统一由本文档与 `.github/CODEOWNERS` 维护。

## 一、成员职责明细

### A · 精确算法
- **算法任务**：四档规模（10、25、50、100）统一使用 CP-SAT，设计选弧、仓库连通、时间窗和容量约束。
- **对照 / 核验任务**：使用现有 10 客户动态规划（`src/vrptw/solvers/exact/dp_10.py`）独立核对 `n=10` 算例最优值；CLI（`vrptw-verify-exact-n10`）与单测共用 `src/vrptw/experiment/exact_verification.py`。
- **公共协助**：维护 `data/reference/` 最优基准真值，并审核数值量化精度与 `SolveResult` 最优性/界字段。
- **核心负责路径**：
  - `src/vrptw/solvers/exact/`（`cp_sat.py`、`dp_10.py`）
  - `src/vrptw/experiment/exact_verification.py`
  - `data/reference/`
  - `tests/test_exact_n10.py`

### B · 确定性启发式
- **算法任务**：先用最便宜可行插入构造路线，再用路线内 2-opt、客户跨路线移动（relocate）和交换（swap）改进。
- **对照任务**：对比纯插入与加局部搜索后的距离和耗时，**直接从主实验日志取数**（核心逻辑在 `src/vrptw/analysis/insertion_vs_ls.py`，入口 `vrptw-extract-insertion-vs-ls`）。
- **公共任务**：负责公共数据读取与预处理（`vrptw-prepare-data`）、距离矩阵计算、唯一初解构造接口（供 B 与 D 共用）及结果汇总表生成（`vrptw-summarize`）。
- **核心负责路径**：
  - `data/dataset.yaml`、`data/processed/`
  - `src/vrptw/core/{data_loader.py, distance.py}`
  - `src/vrptw/solvers/initial_solution.py`
  - `src/vrptw/solvers/heuristic/`（`local_search.py`、`greedy_ls.py`）
  - `src/vrptw/analysis/{insertion_vs_ls.py, tables.py}`
  - `tests/test_data_and_init.py`、`tests/test_heuristic_ls.py`

### C · 蚁群算法（ACO）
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

### D · 大邻域搜索（LNS）
- **算法任务**：从 B 提供的可行初解出发，每轮移除约 `10%` 客户，交替使用随机移除和高距离贡献移除，再优先插回可行位置最紧张的客户。
- **对照任务**：对比交替移除与纯随机移除，保持移除数量、修复规则、平局规则和预算一致（`configs/ablations/lns_destroy.yaml`）。
- **公共任务**：负责独立路线校验器与批次离线复核（`vrptw-validate`，不依赖任何求解器内部状态与缓存）。
- **核心负责路径**：
  - `src/vrptw/core/validator.py`
  - `src/vrptw/experiment/audit.py`
  - `src/vrptw/solvers/lns/`（`destroy.py`、`repair.py`、`lns_solver.py`）
  - `configs/ablations/lns_destroy.yaml`
  - `tests/test_validator.py`、`tests/test_lns.py`、`tests/test_solvers_smoke.py`

---

## 二、共享文件合入负责人（防止 Git 冲突）

并行开发前先合入一个小体积 **契约 PR** 锁定公共接口；后续对以下共享文件的修改遵循 `.github/CODEOWNERS` 审签：

| 共享文件 | 合入负责人 | 审核协作者 |
| :--- | :--- | :--- |
| `docs/interface_spec.md` | 全员共同确认 | A / B / C / D |
| `src/vrptw/core/schema.py` | B（实例/数据结构） | A（最优性字段）、D（路线/校验字段）、C（日志字段） |
| `src/vrptw/solvers/{base,registry}.py` | C | A / B / D（各算法通过注册表自注册，无需改 `runner.py`） |
| `src/vrptw/cli.py` & `Makefile` | C | A / B / D |
| `data/dataset.yaml` & `data/processed/` | B | A（确认 `n=10` 与主实验一致；单测负责防漂移校验） |
| `configs/main_benchmark.yaml` | C | A / B / D |
| `pyproject.toml` | C | 全员（核心依赖与 `analysis`/`dev` 可选依赖保持分层） |

---

## 三、首个合入里程碑验收标准

在开始大规模四档实验前，团队先以 **1 个带紧时间窗、必须出两辆车的 10 客户夹具** 完成端到端联调验收：
1. A 的 `CP-SAT` 与现有 `dp_10` 通过 `experiment/exact_verification.py` 在同一数值口径下得到完全一致的最优值，且 `vrptw-verify-exact-n10` 校验通过（退出码 `0`）；
2. D 的 `validator.py` 独立复算两边路线均通过校验，且重算目标值一致；
3. C 的 `vrptw-run-batch` 成功驱动 4 个求解器并写出可相互追溯的 `run_meta.json`、`runs.jsonl` 与 `traces.jsonl`，`vrptw-validate` 离线复核通过；
4. B 能通过 `vrptw-extract-insertion-vs-ls` 从 `runs.jsonl` 直接提取纯插入与 `+LS` 的距离、车数与耗时对比。
