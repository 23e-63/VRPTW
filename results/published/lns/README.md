# LNS 统一初解复跑汇总

批次 `shared-init-20261217-131954` 使用启发式分支 `f8dd9a7` 的公共初解，优先向已有路线插入客户。

## 正式选型

选定 **`alternating_10`**，其配对得分为 27.03%。实测最高分为 `related_30`（配对得分 62.03%，重抽当选率 46.74%）。领先组未达到 70% 重抽门槛，保留默认组。 [调参归档](../tuning/lns/r1g3-shared-init/README.md)

## 独立 test

|客户数|可行运行|平均最终距离|平均车数|
|---:|---:|---:|---:|
|10|60/60|295.80|3.08|
|25|60/60|498.67|5.25|
|50|60/60|794.07|8.73|
|100|60/60|1315.00|15.82|

[独立 test 归档](test-shared-init/README.md)

## 移除策略消融

交替组胜、平、负分别为 189、111、100 对。距离差为交替组减纯随机组。

|客户数|交替胜/平/负|平均距离差|
|---:|---:|---:|
|10|10/85/5|-0.27|
|25|39/23/38|1.02|
|50|56/3/41|-2.51|
|100|84/0/16|-25.22|

[消融归档](../ablations/lns/destroy-shared-init/README.md)

## 离线复核

|实验|可行运行|最终单车路线|初解快照|轨迹点|
|---|---:|---:|---:|---:|
|调参|1800/1800|9503|1800|28331|
|独立 test|240/240|1973|240|7133|
|消融|800/800|6818|800|17734|

三批归档的路线与文件 SHA-256 均通过复验。每批使用单进程、单线程串行执行。实际运行源码与数据的指纹记录在各批次的元数据中。

## 复现

在仓库根目录执行，使用仓库协议所列 Python 和依赖版本。下列命令复核三批路线和轨迹，并重建入稿表和补充重抽结果。

```sh
python -m vrptw.datasets verify
vrptw-validate --batch-dir results/published/tuning/lns/r1g3-shared-init
vrptw-validate --batch-dir results/published/lns/test-shared-init
vrptw-validate --batch-dir results/published/ablations/lns/destroy-shared-init
python -m vrptw.analysis.lns_report \
  --batch-dir results/published/tuning/lns/r1g3-shared-init \
  --test-dir results/published/lns/test-shared-init \
  --ablation-dir results/published/ablations/lns/destroy-shared-init \
  --sensitivity-csv report/build/lns/bootstrap-sensitivity.csv
```

各批次的 config.yaml 保存当时使用的配置。可通过 vrptw-run-batch 的 --config 和 --batch-id 参数在新目录重跑。墙钟预算和降温依赖实测时间，重跑与归档之间可能出现距离和轨迹差异。
