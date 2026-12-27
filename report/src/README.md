# VRPTW 中文研究报告编写与编译指南（`report/src/`）

封面个人信息由提交人填写。在 report/src/main.tex 开头的 `reportMajor`、`reportClass`、`reportLeader`、`reportMembers` 和 `reportDate` 命令中填写专业、班级、组长、其他成员和日期，成员列表不重复列出组长。编译后封面、摘要及目录单独成页，正文从第 1 页开始。

本报告采用 **`ctexart` + `subfiles`** 模块化架构：
- **主文档（公共部分）**：`main.tex` 负责整篇整合，`preamble.tex` 统一宏包与数学符号，`sections/01_problem_model.tex` 统一承载问题描述与数学建模，由 `@23e-63` 统筹维护。
- **四大算法独立模块**：每位成员拥有独立的 `.tex` 章节、图表目录与表格片段目录，均支持**单独编译预览**与**无缝合入主文档**。

## 模块与负责人对应表

| 模块 | 章节源文件 | 图表目录 | 表格片段目录 | 负责成员 |
| :--- | :--- | :--- | :--- | :--- |
| 公共（摘要/建模/总对比/结论） | `sections/00_*.tex`、`01_*.tex`、`06_*.tex`、`07_*.tex` | `report/figures/common/` | `tables/common/` | `@23e-63`（统筹） |
| 精确算法（整数路线搜索 / Routing 与 CP-SAT 独立验证） | `sections/02_exact.tex` 与 `sections/exact_results.tex` | `report/figures/exact/` | `tables/exact/` | `@23e-63` |
| 确定性启发式 | `sections/03_heuristic.tex` | `report/figures/heuristic/` | `tables/heuristic/` | `@yummyGiveEnergy` |
| 蚁群算法（ACO） | `sections/04_aco.tex` | `report/figures/aco/` | `tables/aco/` | `@Hub-LTXdev` |
| 大邻域搜索（LNS） | `sections/05_lns.tex` | `report/figures/lns/` | `tables/lns/` | `@Tr1kz7` |

## 编译方式

两份主文档都使用 TeX Live 随附的 Fandol 中文字体。精简安装请检查 `kpsewhich FandolSong-Regular.otf` 能否定位字体。精确求解专项报告使用 LuaLaTeX 和 Latin Modern Math，以便复制中文和数学符号。总稿与章节预览沿用 XeLaTeX。参考文献由 latexmk 自动调用 BibTeX 处理。

正文、各级标题、公式、图表文字与链接统一使用黑色，链接保留跳转功能。成稿不设页眉、装饰线或编译日期，页脚仅保留居中页码。图中用线型、点形和分图区分方法。实验所需的时间窗、计算时限和实际耗时按原始记录列示。

公式整组居中，共用一个右侧编号。并列定义和条件在组内左对齐，在 `aligned` 中把 `&` 放在每行首个符号前。优化模型将目标与约束的表达式、索引范围分别对齐，长等式在加减号处换行并缩进。符号解释和推导理由写入正文。

表题在上，图题在下。表格正文统一用 `\small`。图表说明用 `\reportnote{...}` 写在图表环境内的末尾，左端对齐并随图表分页。独立章节预览沿用专项报告的标题和公式样式，预览标记只在单独编译时显示。

### 1. 使用仓库根目录 `Makefile`（推荐）

```bash
# 编译精确求解专项报告 -> 输出至 output/pdf/R1G3-exact.pdf
make report-study

# 编译完整报告 -> 输出至 report/build/main.pdf
make report

# 单独编译预览某个模块 -> 输出至 report/build/<module>/0X_<module>.pdf
make report-module MODULE=exact
make report-module MODULE=heuristic
make report-module MODULE=aco
make report-module MODULE=lns

# 也可预览公共章节：abstract_intro / problem_model / benchmark / conclusion
make report-module MODULE=problem_model

# 清理编译中间文件与输出目录
make report-clean
```

### 2. 手动或编辑器（VS Code LaTeX Workshop / TeXstudio / Overleaf）编译

- **编译器**：专项报告用 `latexmk -lualatex study.tex`。总稿用 `latexmk -xelatex main.tex`。两者都以 `report/src/` 为工作目录。
- **单模块预览**：直接打开自己的 `sections/0X_<module>.tex` 并以 `sections/` 为工作目录执行 `latexmk -xelatex` 即可生成独立预览 PDF（顶部会自动显示预览标题，文末自动附带本模块引用到的参考文献）。
  - 注意：单独预览模块时，跨文件引用主建模公式（如 `\eqref{eq:model:obj}`）会暂时显示 `??`，合入 `main.tex` 整篇编译后会自动解析。

## 协作写作规范（防冲突）

1. **禁止在子模块重复加载宏包**：所有公共宏包与自定义数学符号统一在 `preamble.tex` 维护；如需新增宏包请提 PR 给 `@23e-63` 统一合入。
2. **图片与表格路径**：
   - 图片统一放入 `report/figures/<module>/`，引用写相对子路径，例如 `\includegraphics[width=0.85\linewidth]{aco/pheromone_ablation.pdf}`，并同步登记到 [report/figures/README.md](../figures/README.md)。
   - 脚本导出的 `.tex` 表格片段放入 `report/src/tables/<module>/`，引用写 `\input{tables/aco/ablation_table}`（`subfiles` 已自动将 `report/src/` 设为 `\input@path`，整篇编译与单模块预览均可自动定位）。
3. **标签命名隔离**：所有 `\label` 必须带模块前缀，例如：
   - 精确算法：`sec:exact:*`、`fig:exact:*`、`tab:exact:*`、`alg:exact:*`、`eq:exact:*`
   - 启发式：`sec:heuristic:*`、`fig:heuristic:*`、`tab:heuristic:*`、`alg:heuristic:*`
   - 蚁群算法：`sec:aco:*`、`fig:aco:*`、`tab:aco:*`、`alg:aco:*`
   - 大邻域搜索：`sec:lns:*`、`fig:lns:*`、`tab:lns:*`、`alg:lns:*`
4. **参考文献**  书目条目放在 `references.bib`。两份主文档都已启用 GB/T 7714 顺序编码制。有引用的子模块在末尾调用 `\subfilebib` 以支持独立预览。

## R1G3 精确求解专项

`study.tex` 复用 01 建模和 02 精确求解。两端独立测试结果由 02 载入，在专项稿中单独成章。06 载入 complexity.tex 与 dataset.tex，分别对应第 4、5 章，随后给出第 6 章的实验结果，07 包含结论与分工协作，专项稿不加载这两个文件。专项稿补充标准题、复核方法和同成本路线实例。它比较整数路线搜索与 Routing、CP-SAT 组成的独立求解流程。附录 A 说明剪枝依据和复核入口，附录 B 保留独立端 40 次未证优测试的上下界与计时。`make report-study` 编译专项报告，`make report` 仍生成包含全部团队章节的总稿。请先按 [结果说明](../../results/published/exact/) 重放数据。图与数值表重建入口见 [图表来源](../figures/README.md)。


各表的分母、复核入口与冻结环境的版本要求见[复核说明](../复核说明.md)。
