# 原始只读算例说明（`data/raw/`）

本目录用于存放未经任何修改的原始 VRPTW 基准算例文件（例如 Solomon `.txt` 算例）。

## 放置与校验规则

1. **只读原则**：放入本目录的文件严禁手工编辑；任何清洗、切片与量化统一由 `vrptw-prepare-data` 根据 [dataset.yaml](../dataset.yaml) 生成至 `data/processed/`。
2. **来源与许可登记**：新增原始数据集时，请在下表补齐来源链接、引用信息与许可说明，并在 `data/dataset.yaml` 中登记每个文件的 `sha256` 校验和。

| 数据集名称 | 来源 URL | 参考文献 / 许可说明 | 登记日期 |
| :--- | :--- | :--- | :--- |
| Solomon VRPTW（示例，放入后更新） | https://www.sintef.no/projectweb/top/vrptw/solomon-benchmark/ | M. M. Solomon (1987), *Operations Research* 35(2):254-265（学术研究基准算例） | TODO |
