# VRPTW 接口规范与实验契约（定稿版）

> 本文档定义四人并行开发的统一数学模型、数值口径、代码分层、配置展开与批次落盘契约。

---

## 1. 统一问题定义

1. **优化目标（默认锁定）**：
   - 在车辆数上限 `max_vehicles` 内**最小化量化整数总行驶距离 `objective_int`**（对应展示距离 `total_distance = objective_int / instance.quantization.scale_factor`）。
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

- 项目倍率为 1，行时等于逐弧欧氏距离按最近整数取整的结果，半数向上。独立校验使用另一套坐标复算。仅以整数总距离为优化目标，公开标准解须按同一规则重算后才能作为上界。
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

- 所有实验配置从仓库根目录读取。`data/dataset.yaml` 索引分区及规模，逐组清单在 `data/manifests/` 下。预处理结果按 `data/processed/<split>/n<scale>/<id>.json` 存储。必须指定唯一分区，`instances: []` 仅展开该分区内所选规模，空集或未知样本一律报错。调参配置仅能读取 `tune`。
- 输入从原始文件到 XML 再到 JSON 逐级验证 SHA-256。已有文件发生漂移时停机。正式实验只读取清单内的 JSON，不可读取制样证书。解封前的测试原文不得用于配置开发。
- **依赖隔离**：
  - `core/validator.py` 严禁导入任何 `solvers` 模块；
  - `solvers/` 层任何文件均不调用 `core/validator.py`（四档双边核验编排位于 `experiment/exact_verification.py`）；
  - `ortools` 在精确算法包中按需导入。独立核验器使用 CP-SAT；`matplotlib`/`pandas` 仅在 `analysis/` 内使用。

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

确定性启发式的每次迭代对应一次接受的改善移动。`max_iterations` 与探索性调参的 `max_moves` 均可设置为非负整数或 `null`，两者同时设置整数时取较小值。上限为 0 时只构造初解。若结束时墙钟时限已经到达，停机原因记录为 `TIME_LIMIT`。

### 统一计时边界
- **计入 `solve_time_sec`**：求解器专属初解构造、CP-SAT 模型构建与求解、局部搜索 / ACO 迭代 / LNS 迭代（使用单调时钟 `time.perf_counter()`）。
- **不计入 `solve_time_sec`**：数据读取、公共距离矩阵预计算、独立校验器复检与日志落盘。

### 四组对照验收细则

`vrptw-summarize` 对精确求解按规模、实例、种子和重复序号配对。`paired_runs` 计入两边都有独立校验通过的可行路线的配对。`paired_proven_optimal_runs` 只计入两边状态均为 `OPTIMAL` 且两个整数目标和两个整数下界完全相等的配对。

| 成员 | 对照分组 | 必须锁定的公平性与验收条件 |
| :--- | :--- | :--- |
| **`@23e-63`** | `exact_dp` vs `exact_cpsat`（四档） | 按实际支持规模记录状态，兼容函数 `solve_dp_10` 限制 `n <= 10`；同子集/车数/容量/时间窗/量化口径；两边均证最优且路线经独立校验；证明最优跑将 `relative_gap_limit=0`、`absolute_gap_limit=0`；主实验限时行准确区分 `FEASIBLE`/`OPTIMAL`/`UNKNOWN` 并记录 `best_bound_int`。 |
| **`@yummyGiveEnergy`** | 纯插入 vs 插入+局部搜索 | 从主实验 `runs.jsonl` 直接取数；进入 LS 前保存冻结的 `initial` 路线快照，两阶段均经 `validator` 独立校验；`init_time_sec` 与 `final_time_sec` 共享同一起点；固定平局规则确保确定性。 |
| **`@Hub-LTXdev`** | 正常信息素（`rho=0.2`） vs 固定等量信息素 | 10 蚂蚁/轮；配对相同实例、种子、距离偏好、候选规则与构造预算（失败尝试亦计入），并同时报告实测耗时。 |
| **`@Tr1kz7`** | 交替移除（随机 / 高距离贡献） vs 纯随机移除 | 配对同一份冻结初解快照；锁定移除数量公式 `max(1, n // 10)`、最紧张优先修复次序、平局规则、接受条件、修复失败回退与尝试轮数，仅 `destroy_mode` 不同。 |

---

### 精确求解与核验边界

- 只有两个独立实现均给出最优状态，且两份合法路线的重算总距离和双方证明下界四值相等，才称为双证。合法目标相等但缺少证明时只记录一致。超时、无解、不可行证明、非法输出必须分开报告。
- `exact_cpsat` 不读取项目算法输出。只有全模型可行域上的有效下界可参与证优，不能采用局部模型的界。性能计时包含特定模型构建及构造解，排除公共输入、编译与外部复核。

## 6. 批次文件

每个新批次保存 `run_meta.json`、`runs.jsonl`、`traces.jsonl`。元数据记录版本、输入指纹、资源、配置，逐行结果记录算法、种子、状态、停止原因、目标、界、车辆、路线、轨迹和独立校验信息。不可覆写同一批次。主测、调参、标准辅助单独汇总。所有图表必须能追溯到实际运行记录。

## R1G3 精确求解专项

[专项协议](exact.md) 采用 `exact_dp` 作为对外兼容标识，当前实现为整数路线搜索。`solve_dp_10` 继续保留为旧子集算法的小图回归入口。正式配对通过 `python -m vrptw.experiment.study` 执行，单图核验同时检查第三方的坐标复算、时间窗、容量和覆盖。`TIME_LIMIT` 和 `RESOURCE_LIMIT` 分别表示时间和资源上限，配合解状态报告。`vrptw-verify-exact` 是要求每对均双证的严格诊断入口，尚未证优的样本会使该诊断返回非零值。正式限时表保留每个样本。
