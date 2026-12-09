# 报告入稿图表来源登记（`report/figures/`）

本目录仅存放最终入选研究报告或汇报材料的定稿图表（由 `results/<batch_id>/figures/` 经导出脚本或手工精选复制而来）。

每新增或替换一张入稿图，必须同步更新下表，确保报告中所有图表都能追溯到具体实验批次（`run_meta.json`）与生成命令：

| 图表文件名 | 来源 `batch_id` | Git Commit | 生成命令 / 脚本 | 备注 |
| :--- | :--- | :--- | :--- | :--- |
| `fig_convergence_n50.pdf`（示例） | `20261209_013000_main` | `<commit>` | `vrptw-plot-convergence --batch-dir results/...` | TODO：放入真实图表后替换 |
