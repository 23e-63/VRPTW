# R1G3 启发式独立测试

批次 `r1g3_heuristic_test` 使用[预先锁定的算子顺序](../../tuning/heuristic/r1g3_operator_order/selected.json)，采用主实验的 `heuristic` 条目。R1G3 `test` 分区的 10、25、50、100 客户各 20 张图，每图用种子 42、单线程求解一次。四档墙钟时限为 30、60、120、300 秒。运行环境为 Python 3.13.18，源码和数据摘要见 `run_meta.json`。

80 次求解均在时限内返回可行解。离线复核逐条检查初解、终解及 2,111 个轨迹点。逐图比较初解和终解，78 图距离缩短，2 图持平。

| 客户数 | 有效配对 | 平均纯插入距离 | 平均终解距离 | 平均距离降幅 | 纯插入耗时中位数（ms） | 完整求解耗时中位数（ms） |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 20/20 | 330.95 | 296.25 | 9.93% | 0.17 | 0.70 |
| 25 | 20/20 | 642.25 | 535.90 | 15.96% | 1.70 | 11.18 |
| 50 | 20/20 | 1107.35 | 896.00 | 18.86% | 10.53 | 106.77 |
| 100 | 20/20 | 1851.25 | 1521.85 | 17.76% | 71.74 | 851.09 |

距离降幅先除以各图初解距离，再按图等权取平均。两种耗时均从同一次求解开始时计起。`insertion_vs_ls.csv` 保存每图的两个阶段，`scale_summary.csv` 保存四档统计，含车数。`config.yaml` 保存实际执行的启发式配置。

在仓库根目录复核现有归档并重新生成 CSV 和 PNG。

```sh
vrptw-validate --batch-dir results/published/heuristic/r1g3_independent_test
python -m vrptw.analysis.insertion_vs_ls --batch-dir results/published/heuristic/r1g3_independent_test --output-dir results/heuristic_analysis_replay
```

重跑历史锁时，检出 `run_meta.json` 记录的 [独立测试提交](https://github.com/23e-63/VRPTW/tree/4a4186fd6c049e1b87ebd1abd6c5760ddcbca8d9)，并在该目录安装项目的实验依赖。

```sh
git worktree add --detach ../VRPTW-heuristic-frozen 4a4186fd6c049e1b87ebd1abd6c5760ddcbca8d9
cd ../VRPTW-heuristic-frozen
python -m pip install -e ".[analysis]"
python -m vrptw.experiment.heuristic_tuning --locked-test results/published/tuning/heuristic/r1g3_operator_order/selected.json --output results/heuristic_test_replay
```
