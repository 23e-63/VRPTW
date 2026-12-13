# VRPTW 接口规范与实验契约（定稿版）

> 本文档定义四人并行开发的统一数学模型、数值口径、代码分层、配置展开与批次落盘契约。

---

## 1. 统一问题定义

1. **优化目标（默认锁定）**：
   - 在车辆数上限 `max_vehicles` 内**最小化量化整数总行驶距离 `objective_int`**（对应展示距离 `total_distance = objective_int / instance.quantization.scale_factor`）。
   - 注：若全员在里程碑 1 前明确决定改为分层目标 `(num_vehicles, objective_int)`，必须同步修改局部搜索接受准则、ACO/LNS 比较器、`traces.jsonl` 全局最优判定、CP-SAT/DP 目标及汇总表。
2. **节点与路径语义**：
   - 仓库节点固定索引为 `0`，客户节点索引为 `1..n`（同时在 `Customer.raw_id` 保留原始算例 ID）。
   - `Instance.scale` 专指客户规模档位（`10 / 25 / 50 / 100`）；距离/时间整数化倍率统一放在 `instance.quantization.scale_factor`。
   - `routes` 表示为客户索引序列的序列（如 `[[1, 4, 2], [3, 5]]`），**不包含首尾仓库 `0`**；校验器与目标计算统一按 `0 -> route -> 0` 补齐仓库起终点。
   - 不允许空路线出现在最终 `routes` 中；所有 `1..n` 客户必须恰好被访问一次。
3. **时间窗、出发时刻与容量语义**：
   - 单车需求之和 `sum(demand[i]) <= vehicle_capacity`；总路线数 `len(routes) <= max_vehicles`。
   - 所有车辆从仓库出发的时刻固定为 `departure[0] = depot.ready_time_int`（标准 Solomon 算例中为 `0`）。
   - 从节点 `u` 到 `v` 的到达时刻 `arrival = departure[u] + travel_time_int(u, v)`。
   - 若 `arrival < ready_time_int[v]`，车辆等待至 `start = ready_time_int[v]`；要求 `start <= due_date_int[v]`（闭区间端点允许恰好到达并立即开始服务）。
   - 服务完成后离开时刻 `departure[v] = start + service_time_int[v]`；返回仓库需满足 `arrival_depot <= depot.due_date_int`。
   - 默认行驶时间等于距离（`travel_time_equals_distance: true`）；若数据集中存在速度换算，须在 `data/dataset.yaml` 显式注明。

---

## 2. 数值精度与量化口径

为避免浮点误差与 CP-SAT 整数化差异导致最优路径漂移，数值规则在 `src/vrptw/core/distance.py` 统一实现并由全员共用：

- **缩放因子 `quantization.scale_factor`**：在 `data/dataset.yaml` 中全局固定（本项目 VRP-REP Solomon C1 XML 声明 `<decimals>0</decimals>`，锁定 `scale_factor: 1`；若后续扩展小数算例可设为 `10` 或 `100`）。
- **取整规则 `quantization.rounding_mode`**：支持 `round_half_up` / `truncate` / `round` / `floor` 并全局统一；本项目锁定 `round_half_up`（遵循 `data/raw/readme.txt` 的 TSPLIB 最近整数四舍五入，整数精确判据为 `lower + (4 * d2 >= (2 * lower + 1) ** 2)`，与 `data/reference/c1_n10_solutions.json` 完全一致）。
- **整数矩阵与浮点展示**：
  - `Instance.distance_matrix_int` 存储量化后的整数距离/时间矩阵，CP-SAT、DP、启发式、ACO、LNS 与校验器统一以此口径判可行与计目标；
  - 展示/汇总距离为 `objective_int / instance.quantization.scale_factor`，日志同时保留精确整数 `objective_int` 以便零误差比对。
- **关于 `validator.py` 复用量化规则的有意设计与兜底**：
  - `core/validator.py` **有意复用** `Instance.distance_matrix_int` 所采用的同一量化口径，确保裁判与所有求解器评估的是同一个数学模型；
  - 为防止 `core/distance.py` 出现共模取整 bug，必须通过 `tests/fixtures/` 中的**独立手算边界夹具**在 `tests/test_data_and_init.py` 逐弧核对距离取整与时间窗边界。
- **CP-SAT 建模注意（`@23e-63`）**：
  - 核查缩放后变量域、弧权和目标和在 `int64` 范围内；
  - 仓库出发时间与回仓时间分开建变量；若使用 `AddMultipleCircuit` 须显式禁用客户自环，并单独施加车数上限、载重与时间窗约束。

---

## 3. 分层依赖、路径基准与输入身份

严格遵循单向依赖，禁止反向引用与跨求解器耦合；所有 CLI 统一由 `src/vrptw/cli.py` 暴露为 `vrptw-*` 命令（参数解析后按需延迟导入业务模块）：

```text
vrptw.cli (延迟导入薄入口)
    ├──> experiment (runner / logger / audit / exact_verification)
    │        ├──> solvers (base / registry / initial_solution / exact / heuristic / aco / lns)
    │        │        └──> core (schema / data_loader / distance)
    │        └──> core.validator（独立调用）
    └──> analysis (insertion_vs_ls / tables / plots，依赖可选组 [analysis])
```

- **路径基准与预处理命名**：所有配置中的相对路径均以**仓库根目录**为基准；预处理输出统一命名为 `data/processed/n<scale>/<instance_id>.json`（例如 `data/processed/n10/C101.json`）。
- **空算例集显式报错**：配置文件中 `instances: []` 表示选用 `data/dataset.yaml` 登记的全部算例；若最终展开结果为空列表，批跑与核验必须立即报错退出，禁止静默空跑通过。
- **防漂移门禁**：`data/processed/` 纳入 Git 便于四人共用，`tests/test_data_and_init.py` 的防漂移测试必须断言重新生成的文件列表**非空**且与已入库文件逐字节/哈希一致。
- **依赖隔离**：
  - `core/validator.py` 严禁导入任何 `solvers` 模块；
  - `solvers/` 层任何文件均不调用 `core/validator.py`（四档双边核验编排位于 `experiment/exact_verification.py`）；
  - `ortools` 在精确算法包中按需导入。优化 DP 使用 GLOP，独立核验器使用 CP-SAT；`matplotlib`/`pandas` 仅在 `analysis/` 内使用。

---

## 4. 数据结构、快照不可变性与 CLI 退出码

完整类型定义见 `src/vrptw/core/schema.py` 与 `src/vrptw/solvers/base.py`：

- `Solver.solve(instance, budget_sec, seed, config, trace_callback, start_time) -> SolveResult`
- **快照防篡改**：求解器内部路线可使用可变 `list[int]`，但构造 `StageSnapshot` 与 `TracePoint` 时会通过 `freeze_routes(...)` 深拷贝冻结为 `tuple[tuple[int, ...], ...]`，确保后续原地邻域修改绝不污染历史快照；序列化到 JSONL 时统一转为嵌套 JSON 数组。
- **独立校验兼容只读序列**：`validate_routes(instance, routes: Sequence[Sequence[int]] | None, reported_objective_int)` 同时接受最终解列表与冻结快照。
- **CLI 退出码契约**：
  - `vrptw-run-batch` 拒绝向已存在的 `batch_dir` 追加写入，成功完成后打印新建的 `results/<batch_id>` 路径；
  - `vrptw-verify-exact` 按主配置运行四档核验，`vrptw-verify-exact-n10` 保留小规模入口。仅在核验实例非空且全部实例满足「CP-SAT 与 DP 均证 `OPTIMAL`、两边路线校验通过、整数目标完全一致」时返回退出码 `0`，否则返回非零退出码 `1`；
  - `vrptw-validate` 严格区分「限时无解/已证不可行」与「提交了非法路线或错误目标值」；当 `total_runs == 0` 或存在任何非法运行/非法轨迹点时返回非零退出码 `1`。

---

## 5. 配置展开规则、计时边界与四组对照验收

### 配置展开规则（`runner.py` 统一实现）
1. **参数合并**：若配置包含顶层 `shared_params`（缺省视为 `{}`），按顶层键执行 `{**shared_params, **solver_entry.get("params", {})}`，同名键由 `solvers[].params` 覆盖；每个 `(algorithm, variant)` 实际生效的完整参数写入 `run_meta.json`。
2. **变体与种子展开**：日志中的 `variant` 直接取自配置项 `solvers[].variant`；确定性算法（`exact_dp`、`exact_cpsat`、`heuristic`）使用 `execution.deterministic_seeds`，随机算法（`aco`、`lns`）使用 `execution.stochastic_seeds`；按种子顺序分配从 `0` 开始的 `repeat_idx`。
3. **线程映射**：若 `exact_cpsat` 未显式覆盖 `num_search_workers`，默认继承 `execution.num_threads`；并记入 `run_meta.json`。
4. **双预算停机**：若同时配置了 `time_budget_sec_by_scale`（墙钟上限）与 `max_iterations`（轮数/尝试上限），**先到者立即停机**，并在 `SolveResult.iterations` 与 `stop_reason` 中如实记录实际完成轮数/尝试次数及停止原因（ACO 失败构造尝试亦计入预算）。

### 统一计时边界
- **计入 `solve_time_sec`**：求解器专属初解构造、CP-SAT 模型构建与求解、局部搜索 / ACO 迭代 / LNS 迭代（使用单调时钟 `time.perf_counter()`）。
- **不计入 `solve_time_sec`**：数据读取、公共距离矩阵预计算、独立校验器复检与日志落盘。

### 四组对照验收细则
| 成员 | 对照分组 | 必须锁定的公平性与验收条件 |
| :--- | :--- | :--- |
| **`@23e-63`** | `exact_dp` vs `exact_cpsat`（四档） | 优化 DP 覆盖四档，兼容函数 `solve_dp_10` 限制 `n <= 10`；同子集/车数/容量/时间窗/量化口径；两边均证最优且路线经独立校验；证明最优跑将 `relative_gap_limit=0`、`absolute_gap_limit=0`；主实验限时行准确区分 `FEASIBLE`/`OPTIMAL`/`UNKNOWN` 并记录 `best_bound_int`。 |
| **`@yummyGiveEnergy`** | 纯插入 vs 插入+局部搜索 | 从主实验 `runs.jsonl` 直接取数；进入 LS 前保存冻结的 `initial` 路线快照，两阶段均经 `validator` 独立校验；`init_time_sec` 与 `final_time_sec` 共享同一起点；固定平局规则确保确定性。 |
| **`@Hub-LTXdev`** | 正常信息素（`rho=0.2`） vs 固定等量信息素 | 10 蚂蚁/轮；配对相同实例、种子、距离偏好、候选规则与构造预算（失败尝试亦计入），并同时报告实测耗时。 |
| **`@Tr1kz7`** | 交替移除（随机 / 高距离贡献） vs 纯随机移除 | 配对同一份冻结初解快照；锁定移除数量公式 `max(1, n // 10)`、最紧张优先修复次序、平局规则、接受条件、修复失败回退与尝试轮数，仅 `destroy_mode` 不同。 |

---

### 精确求解与核验边界

- `exact_dp` 在 10 个及以下客户时直接枚举单车可行标签并做集合划分。更大规模的原生定价器使用 128 位客户掩码，支持本库 25、50、100 客户的 C1 参数（容量 200，需求为正且为 10 的倍数，仓库时域 0 至 1236，服务时间 90）。
- 将客户间距离不超过 6 的连通分量作为初始路径组。初始组不可覆盖或超过搜索资源上限时，记录未证优状态。定价和最终路线筛选始终允许跨组，车辆数只受给定上限约束。
- GLOP 给出权重候选，按千分位转为整数。全局定价确认每条可行路线的千倍成本至少是所含客户权重之和加上非负车辆权重。所有客户的权重之和加最少车辆数乘车辆权重，除以 1000 后给出有效下界。按整数目标从该下界向上搜索，每轮只枚举约化成本不超过目标与下界之差的路径，再用集合划分 DP 检查精确覆盖。
- `exact_cpsat` 不读 DP 输出。在 50、100 客户时默认启用增强线性化、容量割和独立的分组 CP 初解与重插入改进，随后对全图求解。两种方法分别计时，各自获得完整预算。状态 `PROVEN_INFEASIBLE` 表示已证明无解时的停止原因。
- `vrptw-verify-exact` 复用主实验中的 DP 参数、规模、输入和种子，附加 `exact_verifier`，输出成对的 `exact_check.csv`。每个 `run_id` 的轨迹保存在 `traces.jsonl`，最终路线、价格证书及独立校验结果保存在 `runs.jsonl`。离线复核重算路线和目标，最优性由双方独立求解证明。

## 6. 批次落盘格式样例与终版归档策略（`results/<batch_id>/`）

每次批跑新建唯一 `<batch_id>` 目录（如 `20261209_013000_main`），禁止覆盖已有目录：

- **`run_meta.json`**：记录 `batch_id`、`experiment_name`、展开后的完整配置（含合并后的 solver 参数）、Git commit 与 dirty 状态、Python/OR-Tools/NumPy 版本、CPU 与 `num_threads`、`data/dataset.yaml` 校验和，以及**本批次实际读取的每个预处理文件路径及其 SHA-256 哈希**。
- **`runs.jsonl` 样例**（每行必含唯一 `run_id`，用于与 `traces.jsonl` 关联）：

```json
{
  "run_id": "20261209_013000_main__n10__C101__heuristic__insertion_plus_ls__s42__r0",
  "instance_id": "C101",
  "scale": 10,
  "algorithm": "heuristic",
  "variant": "insertion_plus_ls",
  "seed": 42,
  "repeat_idx": 0,
  "status": "FEASIBLE",
  "stop_reason": "LOCAL_OPTIMUM",
  "objective_int": 1245,
  "total_distance": 124.5,
  "num_vehicles": 2,
  "best_bound_int": null,
  "solve_time_sec": 0.0184,
  "iterations": 7,
  "routes": [[1, 3, 5], [2, 4, 6, 7, 8, 9, 10]],
  "stage_snapshots": {
    "initial": {
      "elapsed_sec": 0.0021,
      "objective_int": 1360,
      "total_distance": 136.0,
      "num_vehicles": 2,
      "routes": [[1, 5, 3], [2, 4, 6, 7, 8, 9, 10]],
      "validation": {"is_feasible": true, "recomputed_objective_int": 1360, "violations": []}
    }
  },
  "validation": {
    "is_feasible": true,
    "recomputed_objective_int": 1245,
    "recomputed_distance": 124.5,
    "num_vehicles": 2,
    "objective_matches_reported": true,
    "violations": []
  }
}
```

- **`traces.jsonl` 样例**（必含 `run_id` 与 `event`，同 `run_id` 下 `elapsed_sec` 单调不减；首个可行解与改善点均带路线快照）：

```json
{
  "run_id": "20261209_013000_main__n10__C101__aco__standard__s42__r0",
  "event": "first_feasible",
  "elapsed_sec": 0.0112,
  "iteration": 1,
  "objective_int": 1410,
  "total_distance": 141.0,
  "num_vehicles": 2,
  "routes": [[1, 2, 3, 4], [5, 6, 7, 8, 9, 10]]
}
```

- **终版报告数据与图表追溯约定**：
  - 普通批次和 `results/tuning/<batch_id>/` 默认由 Git 忽略。通过校验的定稿批次复制至 [results/published/](../results/published/)，保留元数据、运行记录、轨迹、统计表和必要图表。保持原始批次号、运行 ID 和补测映射，避免汇总重复计数。
  - 调参候选配置位于 [configs/tuning/](../configs/tuning/)。调参、消融与主实验分别归档，正式结果目录不作为批跑输出目录。
  - 入稿图表复制至 `report/figures/` 时，必须在 `report/figures/README.md` 登记来源 `batch_id`、Git commit 与生成命令。
