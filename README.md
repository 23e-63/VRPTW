# VRPTW 四人协作研究项目

本项目面向 **带时间窗车辆路径问题（VRPTW）**，在统一问题定义、统一数值口径、独立路线校验与可追溯实验日志框架下，对比 4 类求解算法（精确算法 CP-SAT / 确定性启发式 / 蚁群算法 ACO / 大邻域搜索 LNS）在 4 档规模（10、25、50、100 客户）下的表现，并完成各自的对照实验。

## 团队分工总览

| 成员 | 算法包 | 对照实验 | 公共任务 |
| :--- | :--- | :--- | :--- |
| **A** | `src/vrptw/solvers/exact/`（CP-SAT 四档规模） | `experiment/exact_verification.py`（现有 10 客户 DP 核对最优值） | `data/reference/`（最优值基准与精度审核） |
| **B** | `src/vrptw/solvers/heuristic/`（最便宜可行插入 + 2-opt/relocate/swap） | `analysis/insertion_vs_ls.py`（从主实验日志直接取数对比纯插入 vs +LS） | `core/{data_loader,distance}.py`、`solvers/initial_solution.py`、`analysis/tables.py` |
| **C** | `src/vrptw/solvers/aco/`（10 蚂蚁、0.2 蒸发、最优强化） | `configs/ablations/aco_pheromone.yaml`（正常更新 vs 固定等量信息素） | `solvers/{base,registry}.py`、`experiment/{runner,logger}.py`、`analysis/plots.py`、`cli.py` |
| **D** | `src/vrptw/solvers/lns/`（~10% 交替破坏 + 最紧张优先修复） | `configs/ablations/lns_destroy.yaml`（交替移除 vs 纯随机移除） | `core/validator.py`、`experiment/audit.py`（独立路线校验与离线复核） |

详细分工与合入责任见 [docs/division_of_labor.md](docs/division_of_labor.md) 与 [.github/CODEOWNERS](.github/CODEOWNERS)，统一接口与实验契约见 [docs/interface_spec.md](docs/interface_spec.md)。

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

## 常用命令

所有命令均在仓库根目录执行，统一通过安装包注册的 `vrptw-*` CLI 或 `Makefile` 调用：

```bash
# 1. 生成预处理后的四档标准化算例（10/25/50/100）
make prepare-data
# 或: vrptw-prepare-data --dataset data/dataset.yaml

# 2. 核对 n=10 下 CP-SAT 与现有 10 客户 DP 最优值是否一致（失败返回非零退出码）
make verify-n10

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
```

## 目录导航

- `docs/`：团队分工与 P0 接口/实验契约文档
- `data/`：`raw/` 原始只读算例、`processed/{n10,n25,n50,n100}/` 预处理算例、`dataset.yaml` 数据清单、`reference/` 最优参考值
- `configs/`：主实验与参数化对照实验配置
- `src/vrptw/`：核心代码包，严格保持单向依赖 `cli -> experiment / analysis -> solvers -> core`
- `tests/`：公共夹具 `conftest.py`、`fixtures/` 与全模块单元测试/端到端烟测
- `results/`：按 `<batch_id>` 隔离的实验产物（含 `run_meta.json`、`runs.jsonl`、`traces.jsonl`、`figures/`；已加入 `.gitignore`）
- `report/`：最终研究报告、汇报材料、来源可追溯的入稿定稿图与交付 PDF
