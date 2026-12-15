# VRPTW 四人协作研究项目 · R1G3

本项目面向 **带时间窗车辆路径问题（VRPTW）**，在统一问题定义、统一数值口径、独立路线校验与可追溯实验日志框架下，对比 4 类求解算法（精确算法 / 确定性启发式 / 蚁群算法 ACO / 大邻域搜索 LNS）在 4 档规模（10、25、50、100 客户）下的表现，并完成各自的对照实验与模块化中文 LaTeX 研究报告。

> 仓库总体 CodeOwner：[@23e-63](https://github.com/23e-63)

## 团队分工总览

| 成员 | 算法包 | 对照实验 | 公共任务 | 报告模块（`report/`） |
| :--- | :--- | :--- | :--- | :--- |
| **[@23e-63](https://github.com/23e-63)** | `src/vrptw/solvers/exact/`（精确求解） | `experiment/exact_verification.py`（CP-SAT 四档交叉验证） | `data/reference/`（参考路线与精度审核）、仓库 CodeOwner | 公共主控与问题建模（`main.tex`、`00/01/06/07`）+ `02_exact.tex` & `figures/exact/` |
| **[@yummyGiveEnergy](https://github.com/yummyGiveEnergy)** | `src/vrptw/solvers/heuristic/`（最便宜可行插入 + 2-opt/relocate/swap） | `analysis/insertion_vs_ls.py`（从主实验日志直接取数对比纯插入 vs +LS） | `core/{data_loader,distance}.py`、`solvers/initial_solution.py`、`analysis/tables.py` | `03_heuristic.tex` & `figures/heuristic/` |
| **[@Hub-LTXdev](https://github.com/Hub-LTXdev)** | `src/vrptw/solvers/aco/`（10 蚂蚁、0.2 蒸发、最优强化） | `configs/ablations/aco_pheromone.yaml`（正常更新 vs 固定等量信息素） | `solvers/{base,registry}.py`、`experiment/{runner,logger}.py`、`analysis/plots.py`、`cli.py` | `04_aco.tex` & `figures/aco/` |
| **[@Tr1kz7](https://github.com/Tr1kz7)** | `src/vrptw/solvers/lns/`（~10% 交替破坏 + 最紧张优先修复） | `configs/ablations/lns_destroy.yaml`（交替移除 vs 纯随机移除） | `core/validator.py`、`experiment/audit.py`（独立路线校验与离线复核） | `05_lns.tex` & `figures/lns/` |

详细分工与合入责任见 [docs/division_of_labor.md](docs/division_of_labor.md) 与 [.github/CODEOWNERS](.github/CODEOWNERS)，统一接口与实验契约见 [docs/interface_spec.md](docs/interface_spec.md)，报告编写与独立编译说明见 [report/src/README.md](report/src/README.md)。

## 当前数据与运行入口

实验单位为一张地图。R1G3 含 50 个 25 客户调参实例、80 个分层独立测试实例和 14 个原始百客辅助实例。随机组固定窗宽 60、服务 10、容量 100、最多 25 车。只最小化逐弧取整的总距离。车数另报。标准组保留原始参数。

|需要查找的内容|入口|
|---|---|
|生成公式、来源、校验、封存和复现|[数据说明](data/README.md) · [协议](configs/protocol.json) · [冻结清单](data/SHA256SUMS)|
|分区及逐例身份|[索引](data/dataset.yaml) · [144 条记录](data/manifest.csv) · [参考路线重算](data/reference/upper_bounds.csv)|
|版本变化和容量预试|[迁移记录](docs/decisions/migration.md) · [容量对照](docs/decisions/capacity.csv)|
|输入与可行性检查|[生成器](src/vrptw/datasets/) · [读取与转换](src/vrptw/core/data_loader.py) · [校验](src/vrptw/core/validator.py)|
|团队实验框架|[接口](docs/interface_spec.md) · [调参配置](configs/tuning/) · [发布约定](results/published/README.md)|

### 从仓库根目录复核

用 `.python-version` 指定的 Python 3.13.18 创建虚拟环境。正式制样的依赖由 `configs/protocol.json` 锁定。以下命令无需联网读取数据。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[analysis,dev]' 'ortools==9.15.6755' 'numpy==2.5.5' 'PyYAML==6.0.4'
make verify-data
make prepare-data
make check
```

安装依赖可能需要联网。复核会检查 SHA-256、原始文件与参考路线、重建后的 XML 和 JSON、分区及见证。预处理只补齐缺失且与登记指纹一致的 JSON，发生内容漂移时停止。`pytest` 中的跳过项对应团队预留的近似算法与联调，不能据此认定这些算法已经实现。批量实验、调参和绘图不会在数据校验中启动。

初始数据提交仅开放调参和标准输入。测试分区连同派生种子和分布报告在同一个认证加密包中。只有保管环境能执行 `make verify-sealed`。精确算法与配置单独提交后才发布测试原文。解封后 `make verify-data` 会自动检查全部 144 例，此时从公开子流即可字节级复现样本。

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

测试集解封后使用冻结的正式参数进行独立测试。纯插入与局部搜索的主实验对照由 `vrptw-extract-insertion-vs-ls` 从主实验批次的 `runs.jsonl` 提取初解快照与最终结果。

```sh
python -m vrptw.experiment.heuristic_tuning --test-selection results/published/tuning/heuristic/r1g3_operator_order/selected.json --output results/heuristic_r1g3_holdout
vrptw-extract-insertion-vs-ls --batch-dir results/<main_batch_id> --output results/<main_batch_id>/insertion_vs_ls.csv
```
