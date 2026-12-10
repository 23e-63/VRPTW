# 报告入稿图表来源登记（`report/figures/`）

本目录仅存放最终入选研究报告或汇报材料的定稿图表（由 `results/<batch_id>/figures/` 经导出脚本或手工绘制/精选复制而来），按公共与四类算法模块分子目录隔离：

- `common/`（`@23e-63` 统筹）：问题示意图、四算法主基准横向对比与收敛曲线总图
- `exact/`（`@23e-63`）：CP-SAT 建模结构图、`n=10` 与 DP 核验相关图表
- `heuristic/`（`@yummyGiveEnergy`）：最便宜插入 / 2-opt / relocate / swap 示意图、纯插入 vs `+LS` 对照图
- `aco/`（`@Hub-LTXdev`）：ACO 流程图、正常信息素 vs 固定等量信息素消融图
- `lns/`（`@Tr1kz7`）：LNS 破坏修复示意图、交替移除 vs 纯随机移除消融图

> 在 LaTeX 中已通过 `\graphicspath{{../figures/}{../../figures/}}` 配置统一图片根目录，引用时直接写相对子路径，例如 `\includegraphics[width=0.85\linewidth]{aco/pheromone_ablation.pdf}`（整篇编译与单模块独立预览均可正常加载）。

每新增或替换一张入稿图，必须同步更新下表，确保报告中所有图表都能追溯到具体实验批次（`run_meta.json`）与生成命令：

| 模块 | 图表相对路径 | 负责人 | 来源 `batch_id` | Git Commit | 生成命令 / 脚本 | 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `common` | `common/fig_convergence_n50.pdf`（示例） | `@23e-63` / `@Hub-LTXdev` | `20261209_013000_main` | `<commit>` | `vrptw-plot-convergence --batch-dir results/...` | TODO：放入真实图表后替换 |
