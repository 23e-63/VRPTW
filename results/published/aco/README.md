# R1G3 蚁群算法复核指南

本目录保存独立验证结果和两项测试共用的计划、环境与批次凭据。复核使用本仓库内的发布文件，不必取得实验机器上的 V1、V2 和本地工作目录，也不需要运行求解实验。

## 快速复核

从仓库根目录执行。Python 版本参见 [项目版本文件](../../../.python-version)，Apple Silicon 请使用原生 arm64 解释器。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[analysis,dev,freeze]"
python -m vrptw.datasets verify
python -m scripts.run_aco_evaluation --check
python -m scripts.verify_aco_results
```

Windows PowerShell 将前两行换成 `python -m venv .venv` 和 `.\.venv\Scripts\Activate.ps1`。检查与复核均不要求 CPU 绑定、防休眠或图形界面。`--check` 审核数据、参数和已证最优值，完整复核再逐批验证路线、事件、排名、重抽样和统计表。`vrptw-verify-aco` 和 `--experiment all` 会启动新求解，请勿将它们用于复核。

成功后查看 `results/reproduced/aco/verification.md` 和 `verification.json`。如需同时导出表格和图，执行一次以下命令即可。

```bash
python -m scripts.verify_aco_results --reproduce
```

命令先在临时目录重算，通过后将结果写入 `results/reproduced/aco/`。`tuning/`、`validation/`、`ablation/` 共含 34 份 CSV、12 组 PDF 和 300 dpi PNG。`evaluation.tex` 汇总验证与消融统计。`figures/` 另含七张中文论文图，流程图由 [flow.tex](../../../report/figures/aco/flow.tex) 单独编译。缺少可用中文字体时会提示并跳过七张中文图，统计仍可复核。可安装 Noto Sans CJK SC 后重试，macOS 也会尝试苹方、黑体和宋体。以本次 JSON 中的 `paper_font` 判断是否生成了中文图。

## 怎么核对数据

| 发布位置 | 实例与对照 | 批次 | 求解记录 |
|---|---|---:|---:|
| [调参](../tuning/aco/) | 50 张 25 客户地图，三阶段筛选 | 150 | 9,150 |
| [独立验证](summary/comparison.csv) | 80 张测试地图，3 个种子，IB 与 MMAS | 80 | 480 |
| [消融](../ablations/aco/) | 同一测试分区，5 个种子，三组对照 | 80 | 1,200 |

1. 每个发布目录的 `manifest.json` 按相对路径列出文件的原始 SHA-256。[验收代码](../../../src/vrptw/experiment/aco_evidence.py) 固定三份清单的指纹。批次标记 `completed/` 指向 `batches/`，用 `run_id` 关联 `runs.jsonl` 和 `traces.jsonl`。本次发布共核对 310 批、10,830 条记录和 147,087 个轨迹点。
2. 按实例指纹读回数据，重新验证每条路线、目标值、时间窗、容量与回仓限制。轨迹从 `first_feasible` 开始，随后只记录严格改善，核对轮次、事件时间、首解时间和最优时间。允许末轮未完成时取得的及时改进和等距的不同合法路线。无解时不得有轨迹。
3. 只用调参分区重新展开 72 组配置，复算各阶段晋级和决赛 10,000 次整图重抽样。将决策与 [冻结文件](../../../configs/aco_lock.json) 和发布副本核对。独立测试不参与选参。
4. 逐实例核对 [精确解证明](../exact/test/)，重算验证和消融的配对指标、按规模分层的 10,000 次整图重抽样区间及图表源数据。记录编号、整数、晋级名单和选择结果精确比较，浮点列相对与绝对容差均为 `1e-10`。发布文件按原字节检查。新生成的图按数据核对，不比较受字体、元数据和后端影响的 PDF、PNG 字节。

## 如何解读结论

调参决赛选出的 MMAS 在独立验证中相对 IB 的配对胜分为 0.4833，95% 区间为 [0.4375, 0.5292]，平均距离改善率为 −3.70%。区间下界未超过 0.5，不能据此认定 MMAS 总体优于 IB。消融以固定信息素为共同基线，IB、MMAS 的平均改善率分别为 14.25%、8.41%。这两种实验使用不同的停止条件，不能把消融改善率当作限时验证的增益。

## 版本与发布边界

- 历史批次保留原始 Windows 路径和源码指纹，读取时兼容两种路径分隔符。原始凭据按字节核对。默认冻结文件仅接受原件或其 LF 检出形式。跨平台源码比对使用相对路径和规范化换行。
- [修复后的求解器](../../../src/vrptw/solvers/aco/aco_solver.py) 单独记录版本。构造、回调或强化耗尽墙钟预算时，时间限制优先。超时强化不算完整轮次，保留实际尝试次数和预算内取得的解。历史统计仍使用批次当时的记录和指纹，未按新规则重写数据。
- 发布人使用 `python -m scripts.publish_aco_results --source <本地结果根目录>` 从正式归档复制已接受批次。该命令需要本地归档，拒绝覆盖内容不同的文件。环境和会话副本去掉了含个人路径的 `executable`，原件摘要和删除字段见 [清单](manifest.json) 的 `redactions`。调参替换关系见 [调参凭据](../tuning/aco/provenance/replacement_manifest.json)，验证与消融共用 [测试凭据](provenance/replacement_manifest.json)。
- [专项 CI](../../../.github/workflows/aco.yml) 在 Windows、Linux 和 macOS 上从新检出运行。复核测试禁止调用 ACO 求解器，并检查发布文件与冻结文件保持不变。项目完整测试和静态检查沿用原有 Linux CI。
