# 独立调参分区

各配置在 50 个 25 客户调参实例上展开，启发式与 LNS 每次运行预算 60 秒，ACO 按阶段分配 1.5、10 和 60 秒。确定性启发式比较算子顺序，种子 142。LNS 比较四种移除策略与三档移除比例的组合，种子 142、143、144。各方法比较对应配置中的变体。精确算法不以测试结果选参数。

先比较每图配对胜分，再对地图等权汇总。无解低于有解，同为失败或等距记平。非默认配置须同时满足整图重抽 10000 次中至少 70% 当选，且总体可行率不低于默认。独立测试固定配置、单独报告，禁止回选。

LNS 默认配置为 `alternating_10`。每图每种子将每个变体与其余变体配对，胜、平、负分别计 1、0.5、0 分。整图重抽使用协议中的 `bootstrap_tune` 种子，每次只有独占最高分的变体计一次当选。正式批次需先通过独立路线复核，再由 `vrptw.analysis.lns_tuning.summarize_lns_tuning` 验收完整性并汇总。

## ACO 调参与复现

完整研究使用 [aco_search.json](aco_search.json)。旧版 [aco.yaml](aco.yaml) 仍可单独比较三种蒸发率。主实验仅读取冻结配置。启发式与 LNS 各自使用原 YAML 模板。

### 正式归档

从干净检出复核请参阅[跨平台操作指南](../../results/published/aco/README.md)。以下命令从发布数据复算全部阶段、验证和消融，不启动求解。省略 `--reproduce` 只导出复核报告。

```bash
python -m vrptw.datasets verify
python -m scripts.run_aco_evaluation --check
python -m scripts.verify_aco_results --reproduce
```

独立验证和主实验共用 `configs/aco_lock.json`。加载前核对[发布清单](../../results/published/tuning/aco/manifest.json)及冻结文件、协议、候选、版次与批次凭据。默认冻结文件中的 Windows 路径标识历史来源，审阅人的机器无需创建该目录。调参决赛选中 `mmas_a10_b20_g00_r01`，平均距离 502.06，胜分 0.8225，按实例重抽 10,000 次的当选频率为 99.14%。

归档保留历史源码指纹。当前加载器仅额外接受已核对的公共模型版本和墙钟截止修复版本。后续求解使用新的求解器指纹，不能与旧批次接续混用。

新批次在 `metadata.stop_decision_sec` 记录从开始求解到判定停止的耗时。审计用它区分墙钟截止与完成轮数上限，并要求轨迹时间不超过停止时间。`solve_time_sec` 仍记录整个调用的实际耗时，包含返回开销。旧批次缺少停止时间字段时，按原有 `solve_time_sec` 复核。

专项 CI 在 Linux 上使用 `.python-version` 指定的 3.13.18，在 macOS arm64 和 Windows x64 上使用 3.13.17 复核兼容性。这些任务都读取相同的已发布数据，正式制样仍遵循 `configs/protocol.json`。

### 正式三组消融与旧模板的区别

正式独立验证和三组消融的配置由 `scripts/run_aco_evaluation.py` 的 `preflight()`、`variants()` 生成，读取 `configs/aco_evaluation.json` 与 `configs/aco_lock.json`。各组共用 10 只蚂蚁，初始信息素为 1，α、β、γ 分别为 1、2、0。

|配置|更新方式|验证种子|消融种子|
|---|---|---|---|
|fixed|从 IB 复制，关闭更新，蒸发率为 0|不参加|42 至 46|
|ib|本轮最优强化，蒸发率 0.2|42、43、44|42 至 46|
|mmas|冻结的历史最优有界强化，蒸发率 0.1，下限为上限的 5%|42、43、44|42 至 46|

验证按规模限时 30、60、120、300 秒，消融每次 200 轮，保护时限 15、30、60、120 秒。已发布的逐例配置、运行和摘要分别在 `results/published/aco/` 与 `results/published/ablations/aco/` 的 `configs/`、`batches/` 与 `summary/`。调参来源为 `results/published/tuning/aco/`。

`configs/ablations/aco_pheromone.yaml` 是旧版两组模板，正式入口核对其消融预算，单独运行模板不会生成 MMAS 组。`configs/main_benchmark.yaml` 的静态 ACO 条目是 IB。常规测试批次由 `src/vrptw/experiment/runner.py` 核验 `aco_lock` 后以冻结的变体和参数覆盖该条目。该路径仅选用一组 ACO，与上述多组比较入口分开。

### 历史归档来源

实验机器上的 `results/tuning/aco_r1g3_final/` 从原始 V1 和补测 V2 归档而来。归档时核对了 137 个沿用批次和 13 个补测批次，复算了三阶段排名、晋级名单、决赛 Bootstrap 和六张图的源数据。原始归档脚本及当时环境见历史提交 `1c580b2`。当前正式复核直接使用[已发布副本](../../results/published/tuning/aco/)，无需再次归档或激活冻结文件。

- `summary/all_runs.csv` 共 9,150 行数据。按 `stage, instance_id, variant, seed` 唯一定位一次求解。
  `action` 为 `import` 或 `rerun`，`source_study` 标识实际求解来源，`original_batch_id` 可追溯 V1。
- `provenance/replacement_manifest.json` 保存每个批次的原始、补测版和归档版凭据、异常计时记录及统计文件哈希。
  归档仅调整输出路径，原始求解和轨迹文件逐字节保留。V1 冻结文件备份在 `provenance/aco_lock_v1.json`。
- `results/tuning/` 按仓库规则仅保存在本地。备份时请一并保留 V1、V2 和正式目录。

### 从头调参（仅用于新研究）

在仓库根目录、已安装 `python -m pip install -e ".[analysis,dev,freeze]"` 的环境下运行。Windows PowerShell 建议先设置 `$env:PYTHONUTF8="1"` 和 `$env:OPENBLAS_NUM_THREADS="1"`。独立测试解封前可以完成整个调参过程。

```powershell
vrptw-tune-aco --dry-run
vrptw-tune-aco --study-dir results/tuning/aco_new_study --finalize
```

第二条指令依次运行三个阶段，完成后复核批次、写入研究目录下的 `aco_lock.draft.json` 并生成图表。草稿记录本次调参结果，供本地分析。该命令不会改写正式锁 `configs/aco_lock.json`。主实验与 `vrptw-verify-aco` 只接受通过发布凭据核验的正式锁，即使草稿选中了相同参数也不能直接使用。

若只需要完成前两轮，将 `--finalize` 换成 `--through 2`。继续运行时使用原目录和 `--finalize`。在同一个目录重复运行会复核完成标记和批次指纹，跳过已完成的地图。一次只运行一个写入进程。进程中断留下的不完整批次保留在原地，重跑这一张地图时创建新批次。保持工作目录、源码、输入和配置不变。改动后另开研究目录。

已经完成三个阶段的研究也可以分别生成草稿和图表。以下命令只复核已有批次，缺少批次时会报错。

```powershell
vrptw-freeze-aco --study-dir results/tuning/aco_new_study
vrptw-analyze-aco --study-dir results/tuning/aco_new_study
```

试跑时复制 JSON，添加 `"instances": ["R1G3TUNE025001A01"]` 并缩短各阶段 `budget_sec`，通过 `--config` 指定副本并省略 `--finalize`。试跑结果不能生成冻结草稿。已有草稿与本次结果不一致时，命令会停止并保留原文件。

### 设计与判定

每只蚂蚁在容量、闭区间服务开始窗和回仓期限允许的客户中抽样，权重为 τ^α × max(1,d)^(-β) × (1 + 剩余时间窗)^(-γ)。候选为空时回仓，车辆耗尽仍未覆盖全部客户则计失败。IB 强化本轮最好解，GB 强化历史最好解。MMAS 强化历史最好解并将有向弧信息素限制在 [0.05 U, U]，U = 1 / (ρ × max(1,L))，首次有解时先置为 U。固定信息素模式完全关闭更新。

| 阶段 | 配置 | 地图 | 种子 | 每次预算 | 晋级 |
|---|---:|---:|---|---:|---|
| 粗筛 | 72 | 50 | 142、143 | 1.5 s | 每策略 4 个，IB 保留默认 |
| 复筛 | 12 | 50 | 142、143 | 10 s | 保留默认与每策略第一，按总榜补至 5 个 |
| 决赛 | 5 | 50 | 142、143、144 | 60 s | 通过稳定性门槛或回退默认 |

各阶段从头求解，合计 9,150 次，单线程预算 67,800 秒。运行顺序种子为 7301。固定轮数可复核随机序列，墙钟截止时间可能导致完成的轮数不同。失败尝试和中断尝试单独记录。

同图同种子下，合法短距离胜出，找到可行解优于无解。等距或均无解记平。每个对手胜、平、负分别记 1、0.5、0，先平均对手和种子，再等权平均地图。并列时依次选择可行率高、RPD 低、CV 低、默认配置、编号小者。RPD 的参照是同阶段同地图最短合法距离，CV 使用至少两次合法结果的样本标准差。二者保留有效覆盖数。

只用决赛结果整图重抽 10,000 次，种子 50401。第一名当选频率至少 70% 且可行率不低于默认时采用它，否则保留默认。频率只描述决赛候选集合中的排名稳定性。测试集不得回选参数。

### 重新求解独立验证和消融（仅用于新实验）

本分支已引入发布提交 `a3a66d8` 的测试分区和 `d029432` 的精确算法测试批次。正式实验从仓库根目录运行。先执行检查，再用一条命令按顺序完成独立验证、三组消融、审计与统计绘图。

```powershell
$env:PYTHONUTF8="1"
python -m scripts.run_aco_evaluation --check
python -m scripts.run_aco_evaluation --experiment all
```

管理脚本使用 [aco_evaluation.json](../aco_evaluation.json)，并核对协议、冻结参数、原消融预算、144 个数据文件对应的实例和精确解证明。单独运行时选择 `--experiment validation` 或 `--experiment ablation`。Windows 上选择可用的高性能核并阻止空闲自动休眠。macOS 不要求绑核，运行时使用 `caffeinate` 阻止空闲休眠并设置 `VECLIB_MAXIMUM_THREADS=1`。串行写入由 Windows 的 `msvcrt` 或 macOS、Linux 的 `fcntl` 文件锁保护。接通电源并保持开盖，主动休眠、重启和关机仍会中断实验。

| 命令参数 | 作用 |
|---|---|
| `--status` | 查看当前实例、已接受记录、批内待核验记录和剩余求解预算上限。消融经常提前结束，预算不等于预计完成时间。 |
| `--resume` | 继续最近选择的实验，校验已完成凭据并跳过有效批次。连续三次异常暂停时，先检查系统状态再恢复。 |
| `--analyze` | 仅从已完成的实验复核并重新生成统计表与图，不调用求解器。 |

本地目录为 `results/evaluation/aco_r1g3/`。每个实例对应一个独立批次。验证有 80 × 6 条，消融有 80 × 15 条。固定信息素、原始 IB、冻结 MMAS 三组共用种子 42 至 46。消融只覆盖迭代上限，MMAS 其余参数沿用冻结文件。两项实验均串行执行，禁止并发写入。配置、求解器或输入指纹变化后不得混用旧批次。

- `validation/summary/` 和 `ablation/summary/` 含逐次记录、实例与规模统计、配对明细和 Bootstrap 区间。每次正常限时无解保留为 UNKNOWN。改善率只计双方有解的配对。
- `full_budget_sensitivity.csv` 仅计三组均完成 200 轮的配对。图 11 只统计截至对应完整轮次已有可行解的记录，配套 CSV 提供覆盖数。
- 各实验 `figures/` 下提供 PDF、PNG、绘图数据和来源。两项实验全部复核通过后生成 `evaluation.tex` 统计摘要。定稿章节依据同批归档独立排版，图表复现说明见[图表来源](../../report/figures/README.md)。在 `provenance/` 下核对环境、补测关系、批次与文件哈希。原始记录和本地归档沿用现有 Git 忽略规则。

#### 旧版单批接口

以下 `vrptw-verify-aco` 会重新求解，仅用于旧的两组消融或独立验证。以下命令没有逐实例恢复功能，不要重复计入上述正式实验。若有同数据集的精确批次，可额外传入 `--exact-batch`，仅对已证最优的地图计算 gap。

```powershell
vrptw-verify-aco --lock configs/aco_lock.json
vrptw-analyze-aco --batch-dir results/<verification>/batches/<batch>
vrptw-run-batch --config configs/ablations/aco_pheromone.yaml
vrptw-analyze-aco --batch-dir results/<ablation_batch>
```

冻结配置与默认基线使用相同的 80 张图和种子 42、43、44。相同配置只运行一次。按规模分层重抽整图，种子 80401。改善率仅计双方可行的配对，报告覆盖率和可行率。总体可行率不降且配对胜分 95% 区间下界超过 0.5 才支持总体改善。信息素消融另用项目原始 IB 和固定等量信息素配置，失败构造也占用每轮 10 次尝试之一。

### 图表与归档

- `stage_*/completed` 连接地图与审计批次。`ranking.csv` 和 `pairwise_comparison.csv` 保存阶段排名和两两胜分。
- `summary/parameter_results.csv` 记录各阶段生效参数、目标值、失败数和运行统计。`summary/selection.json` 记录选择理由。
- `figures/` 的 01–03 为粗筛箱线图、边际均值及交互热力图。主效应为同其余参数下与参考水平的配对差，交互效应为差中差。仅解释短预算下的效果。箱体为四分位距，须线为 1.5 倍四分位距内的极值。
- 04–06 为决赛配对胜分、当选频率和收敛轨迹。横线或竖线为整图重抽的 95% 百分位区间，频率图虚线为 70% 门槛。C1 等短名对应决赛名次，可在配套 CSV 中查到完整参数编号。距离曲线只计当时已有解的地图，同时展示可行率。
- 07、09、10 位于独立验证，08、11、12 位于消融。图使用 80 或 160 mm 版心、嵌入字体的 PDF 和 300 dpi PNG，来源见 `sources.json`。正式归档遵循 [结果发布约定](../../results/published/README.md)，不将短预算试跑作为正式结论。
