# R1G3 确定性启发式算子顺序对照

正式批次 `r1g3_heuristic_operator_order` 使用 [团队配置](../../../../../configs/tuning/heuristic.yaml)。两种顺序在同一批 50 张 25 客户调参图上各跑一次，种子 142，单线程，每例 60 秒。100 次求解与 1,620 个轨迹点均通过独立路线复核，两组各有 50 个可行解、零次超时。

默认的 2-opt 优先平均距离为 535.40。Relocate 优先平均距离为 534.42，逐图取得 17 胜、20 平、13 负，配对胜分为 0.54。10,000 次地图重抽的当选率为 74.23%，超过 70% 的门槛，因此主实验采用 Relocate → 2-opt → Swap。

- `run_meta.json`、`runs.jsonl`、`traces.jsonl` 保留输入摘要、执行版本、路线和轨迹。`insertion_vs_ls_tune.csv` 由这批调参日志提取初解和最终解。
- `candidate_summary.csv` 与 `paired_comparison.csv` 记录两种顺序的汇总和逐图比较。`selection.csv`、`selection_map_points.csv` 和 `bootstrap_draws.csv` 记录选优分数和每轮整图重抽。重抽向量的列次序与 `selection_map_points.csv` 中默认配置的逐图次序一致。
- `selected.json` 锁定正式配置、求解源码摘要和独立测试预算。80 张独立测试图仍处于封存状态。

从仓库根目录复核和重现：

```sh
vrptw-validate --batch-dir results/published/tuning/heuristic/r1g3_operator_order
vrptw-run-batch --config configs/tuning/heuristic.yaml --batch-id heuristic_tune_replay
python -m vrptw.experiment.heuristic_tuning --official-batch results/tuning/heuristic_tune_replay --output results/tuning/heuristic_tune_replay/analysis
```
