# 原始只读算例说明（`data/raw/`）

本目录存放未经任何修改的原始 VRPTW 基准算例文件（VRP-REP XML v1.0.0 格式，Solomon 1987 Set C1）。

## 放置与校验规则

1. **只读原则**：本目录中的原始 XML 文件与 `readme.txt` 严禁手工编辑；任何清洗、切片与 JSON 标准化输出统一由 `vrptw-prepare-data` 根据 [dataset.yaml](../dataset.yaml) 生成至 `data/processed/`。
2. **数值口径说明**（详见本目录 [readme.txt](readme.txt)）：全部 XML 文件均声明 `<decimals>0</decimals>`，遵循 TSPLIB 最近整数四舍五入规则（`round_half_up`：`floor(hypot + 0.5)`，无浮点误差整数判定为 `lower + (4 * d2 >= (2 * lower + 1) ** 2)`），对应 `scale_factor = 1`。
3. **来源与许可登记**：所有文件的 `sha256` 校验和已登记于 [data/dataset.yaml](../dataset.yaml)。

| 数据集名称 | 包含文件 | 格式与来源 | 参考文献 / 许可说明 | 登记日期 |
| :--- | :--- | :--- | :--- | :--- |
| Solomon 1987 — Set C1 | `C101`–`C109` × `{025, 050, 100}.xml`（共 27 个）+ `readme.txt` | VRP-REP XML v1.0.0（https://www.vrp-rep.org/ / SINTEF Solomon 基准） | M. M. Solomon (1987), *Operations Research* 35(2):254-265（学术研究基准算例） | 2026-12-09 |
