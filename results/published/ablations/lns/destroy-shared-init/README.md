# R1G3 LNS 共用初解实验

批次 `lns-r1g3-ablation-1w-shared-init-20261217-131954` 使用启发式分支 `f8dd9a7` 的公共初解。共复核 800 次运行及 17734 个轨迹点，其中 800 次得到可行解。

按仓库正式设置固定两组的移除比例为 10%，对照交替与纯随机移除。详见 [逐对结果](paired.csv) 和 [分层汇总](scales.csv)。

[配置](config.yaml) · [运行元数据](run_meta.json) · [路线](runs.jsonl) · [轨迹](traces.jsonl) · [审计结果](audit.json) · [来源](provenance.json) · [文件校验值](checksums.json)

复核命令为 `vrptw-validate --batch-dir results/published/ablations/lns/destroy-shared-init`。
