# R1G3 蚁群调参归档

[跨平台复核步骤](../../aco/README.md)使用本目录重算排名，不需要旧版工作目录。研究配置及 72 组候选分别见 [study_config.json](study_config.json) 和 [candidates.json](candidates.json)。

| 阶段 | 每图配置 × 种子 | 单次预算 | 求解数 | 选择证据 |
|---|---|---:|---:|---|
| 初筛 | 72 × 2 | 1.5 s | 7,200 | [每策略四组](stage_1/promoted.json)，IB 保留默认配置 |
| 复筛 | 12 × 2 | 10 s | 1,200 | [保留五组](stage_2/promoted.json)，覆盖默认与各策略第一名 |
| 决赛 | 5 × 3 | 60 s | 750 | [最终排名](stage_3/ranking.json) 和 [选择结果](summary/selection.json) |

每阶段均使用相同的 50 个调参实例。前两阶段用种子 142 和 143，决赛增加 144。先在同实例、同种子下配对，再对实例等权平均。决赛配置 `mmas_a10_b20_g00_r01` 平均距离 502.06、配对胜分 0.8225，按整图重抽 10,000 次的当选频率为 99.14%。频率描述决赛集合中的排名稳定性。

[逐次记录](summary/all_runs.csv)保留实际批号。137 批沿用原结果，13 批因原计时异常整批补测。[替换清单](provenance/replacement_manifest.json)保留替换前后凭据。[原冻结文件](provenance/aco_lock_v1.json)与[正式冻结文件](aco_lock.json)分别留存。完整计分及晋级规则见[实验设计](../../../../configs/tuning/README.md)。
