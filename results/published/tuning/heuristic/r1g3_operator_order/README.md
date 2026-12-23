# R1G3 确定性启发式算子顺序对照

正式复核批次 `r1g3_heuristic_protocol_tune` 使用 [团队配置](../../../../../configs/tuning/heuristic.yaml)。两种顺序在同一批 50 张 25 客户调参图上各跑一次，求解种子 142，单线程，每例 60 秒。100 次求解与 1,620 个轨迹点均通过独立路线复核，两组各有 50 个可行解、零次超时。Python 3.13.18 下复跑的逐次初解、终解及距离与[原归档](https://github.com/23e-63/VRPTW/tree/f8dd9a7ed6b878db59cd7c12cb76e23c0bc6fe4e/results/published/tuning/heuristic/r1g3_operator_order)一致。

默认的 2-opt 优先平均距离为 535.40。Relocate 优先平均距离为 534.42，逐图取得 17 胜、20 平、13 负，配对胜分为 0.54。使用协议种子 50401 按地图有放回重抽 10,000 次，只给独占最高分的配置计一次当选。Relocate 优先独占第一 7,315 次，当选率 73.15%，达到 70% 门槛，因此主实验采用 Relocate → 2-opt → Swap。

- `run_meta.json`、`runs.jsonl`、`traces.jsonl` 保留输入摘要、执行版本、路线和轨迹。`insertion_vs_ls_tune.csv` 由这批调参日志提取初解和最终解。
- `candidate_summary.csv` 与 `paired_comparison.csv` 记录两种顺序的汇总和逐图比较。`selection.csv`、`selection_map_points.csv` 和 `bootstrap_draws.csv` 记录选优分数和每轮整图重抽。重抽向量的列次序与 `selection_map_points.csv` 中默认配置的逐图次序一致。
- `selected.json` 锁定正式配置、求解源码摘要和独立测试预算。该锁在 [独立测试](../../../heuristic/r1g3_independent_test/) 前提交。

在仓库根目录用现有归档复算选优。当前源码的指纹发生变化时，分析程序会读取 `run_meta.json` 记录的 [求解提交](https://github.com/23e-63/VRPTW/tree/51f196453afaba7764b6fb6b53315426ea2e168d)，逐文件校验原始源码摘要，并生成与归档相同的锁。若是浅克隆，可用 `git fetch --unshallow origin` 获取完整提交历史。

```sh
vrptw-validate --batch-dir results/published/tuning/heuristic/r1g3_operator_order
python -m vrptw.experiment.heuristic_tuning --official-batch results/published/tuning/heuristic/r1g3_operator_order --output results/tuning/heuristic_archive_recheck
python -m vrptw.analysis.insertion_vs_ls --batch-dir results/published/tuning/heuristic/r1g3_operator_order --output-dir results/tuning/heuristic_archive_plots
```

使用当前源码重新求解并生成对应的新锁。

```sh
vrptw-run-batch --config configs/tuning/heuristic.yaml --batch-id heuristic_tune_replay
python -m vrptw.experiment.heuristic_tuning --official-batch results/tuning/heuristic_tune_replay --output results/tuning/heuristic_tune_replay/analysis
```
