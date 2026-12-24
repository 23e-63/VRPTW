# R1G3 两种精确方法的逐例记录

三份批次分别为 `R1G3-exact-v1-tune`、`R1G3-exact-v1-test` 和 `R1G3-exact-v1-standard`。每图各运行自研整数路线搜索 `exact_dp` 和独立 OR-Tools 弧模型 `exact_cpsat` 一次。后续审查不向求解器提供信息。原始时间、搜索轨迹、未证优结果均保留。

|需要的结果|文件|
|---|---|
|144 张图逐例证明状态、成本、误差区间和两端停止原因|[paired.csv](paired.csv)|
|按调参分区及各测试规模汇总的证优与配对结果|[proofs.csv](proofs.csv)|
|各端可行率分子、证明、时限、资源、首解、终止和自身 Gap|[solvers.csv](solvers.csv)|
|仅对 80 张独立测试地图的整图配对分层重抽|[bootstrap.csv](bootstrap.csv)|
|合盖睡眠对独立端计时的事后敏感性检查|[sensitivity.csv](sensitivity.csv)|
|另读 XML 反向审查两端可行值和自研整数下界|[reverse.csv](reverse.csv)|
|路径、证据及复算|[调参](tune/) · [独立测试](test/) · [标准题](standard/)|
|输入、方法和审查说明|[数据](../../../data/README.md) · [算法](../../../docs/exact.md) · [复核](../../../docs/decisions/validation.md)|

## 从一个实例追溯

1. 在总表按 `instance_id` 定位，用 `split` 进入对应子目录。`routes_` 前缀对应自研端，`cp_` 对应独立端。`runs.csv` 的 `routes` 为嵌套数组，每个内层数组是一辆车按顺序访问的客户，隐含从 0 出发并回到 0。顺序不按车数或成本二次排序。
2. 用 `run_id` 在 `runs.jsonl` 读取完整记录。自研端的 `metadata.proof_data` 保存整数客户价、车辆价、三元组费用和首客修正，`lower_history` 为下界更新。独立端保留 `native_status`、原始响应、提示来源、上下界、计时和搜索配置。`traces.jsonl` 每条都是完整的首解或严格改善的可行路线。
3. `reviews.jsonl` 的 `left`、`right` 分别对应自研、独立端。每车都有到达时刻、等待、服务开始、累计配送、回仓和路线长度。`fixed_arc_costs` 为固定路线后重建模型的费用，`replay` 为自研整数界重放，`exhaustive` 用于 10 和 25 客户的额外穷举。固定弧子问题、重放和反向审查不构成额外的原生全局证优次数。
4. `run_meta.json` 保存输入路径、哈希、源码、版本、机器和提交。`recovery.json` 记录各图选用的整块尝试及中断。`checksums.json` 登记本分区六个文件的 SHA-256。整个结果目录由版本库追溯。

## 统计口径

- `OPTIMAL` 有同值界及可行解。`FEASIBLE` 有合法路线而未证优。`UNKNOWN` 没有足以判定的结论。`INFEASIBLE` 需全局不可行证明，遇到有已知见证的正式实例将触发冲突调查。`TIME_LIMIT` 和 `RESOURCE_LIMIT` 独立记录终止原因。运行超时不抹掉时限内的可行解。
- 以一张图为单位，`dual`、`single` 和 `none` 分别统计双证、单证和未证。只在前两种填 `optimum`。`comparison` 仅表示两个已回放的可行值是否同距。同距时车数和路线都可能不同。`reference` 仅对辅助原题提供经整数复算的外部可行上界。
- `gap` 为联合区间的相对宽度 $(U-L)/U$，带求解器前缀时用其自身的可行成本和下界。`optimal_error` 仅相对已证最优值计算。另给相对未知最优值的可证误差区间 `error_lower` 与 `error_upper`，端点分别为 $z/U-1$ 和 $z/L-1$。缺可行值或分母不为正时不推断相应偏差。间隙与相对偏差均为小数，转为百分数须乘 100。
- `distance_delta` 是双方都有解时自研减独立端的距离，`relative_delta` 再除以独立端距离。负数表示自研距离更短。合法胜失败，同值或双失败记半分。总胜分和条件距离差都按四个测试规模等权。若任一层无双方共同合法值，全域条件差留空。`solvers.csv` 的首解时间、车数、成本和间隙分别按有相应字段的运行统计。终止时间包括达到时限或资源上限的运行。
- `bootstrap.csv` 只用独立测试集。每轮在各规模内按 ID 升序候选表有放回抽 20 张图，三个指标复用重抽索引。`pct025`、`pct975` 为点态百分位区间。若存在无法定义对应指标的重抽则列出有效次数且区间留空。保守 Hoeffding 区间只适用于本次一个有界胜分对比。标准题不并入区间。

## 计时异常的处理

总表中 `utc_sec` 是结果记录的 UTC 终止时刻减开始时刻。`clock_delta_sec` 减去了求解器单调时钟秒数。差值包括调用开销，自研端每个进程首次加载还涉及编译。独立端 `cp_clock_alert` 标出绝对差超过 1 秒的记录。这是看到机器休眠后的检查规则，单凭差值无法判断原因。参见 [计时复核](../../../docs/decisions/validation.md)。

`sensitivity.csv` 第一行重算实际的分层等权胜分、距离差与相对差。第二行是一个假设情景，保持全部地图、自研解和未标记的独立端输出，令被标记的独立端都恰好达到已证全局最优值。若任何一张标记图缺少全局证明，第二行相应汇总留空。该行不计为一次运行，也不更改独立端证明数、主统计、重抽区间或时间记录。

## 在仓库根目录重放

```sh
make verify-data
make check
make study-audit
make study-review
```

`make study-audit` 按原顺序验证全部元数据、输入、运行、路线、轨迹、整数界和固定弧模型。`make study-review` 重新计算汇总表及反向证据表并逐字节比对。两者都不启动新的正式计时。`make study-figures` 从已核对结果重建图和数值表。`make report-study` 编译独立中文报告。

如需另批计时，使用 [运行指南](../../../docs/exact.md) 中的新目录。运行结束后执行 `make study-audit PUBLISHED=该目录`，再用 `make study-tables PUBLISHED=该目录` 生成新的数值表。不得用额外运行代替这里的首次记录。独立审查虽不调用参评优化过程，最坏开销仍随证明所需的候选路线和覆盖组合数增长。
