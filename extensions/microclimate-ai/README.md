# MicroClimateAI

MicroClimateAI 是 WPAgent 的独立扩展模块。当前版本先解决训练前最基础的一件事：从 WPAgent 产物记录和明确配置的数据目录中找到真实文件，并形成可追溯的配对关系。

- 模型 A：ERA5、GIS 和 WRF 配置，对应最高分辨率 WRF 输出。
- 模型 B：PALM 动态驱动、静态驱动和配置，对应同一次运行产生的 PALM 输出。

当前实现不读取完整气象变量、不构建训练张量，也不训练模型。

```powershell
python -m pip install -e .
python -m microclimate_ai.cli build --config configs/source_scan.yaml
```

生成的 JSON 默认写入 `workspace/`。

默认生成：

- `source_catalog.json`：逐文件数据目录及轻量元数据。
- `model_a_file_groups.json`：模型 A 匹配成功的输入和目标文件组。
- `model_b_file_groups.json`：模型 B 匹配成功的输入和目标文件组。
- `model_a_unresolved.json`、`model_b_unresolved.json`：未匹配记录及具体原因，不计入正式数据组。
- `model_a_superseded.json`、`model_b_superseded.json`：输入和目标范围等价但未被选中的重复或旧版本。
- `model_a_dataset_split.json`、`model_b_dataset_split.json`：读取完整气象场之前确定的数据集归属。

匹配失败不会猜测文件，也不会进入正式文件组；诊断文件会保留缺失或冲突原因。

版本选择只合并输入内容、时间范围、空间范围和目标网格等价的运行。不同 namelist 或不同 PALM 配置被视为不同物理试验，不会因为属于同一案例而删除。等价版本优先保留输出文件更完整、输出数据量更大、完成时间更新的一次。

数据集划分以 SimulationCase 和时空重叠关系组成独立单元。同一案例，或区域与时段同时重叠的运行不会进入不同数据集。独立单元不足时只生成开发用划分并明确告警，不会为了满足比例强行拆开相关数据。归一化统计只能在训练集上计算。

`configs/source_scan.yaml` 可配置 `wps_geog_dirs`。模块直接读取 WPS geog 的 `index` 和二进制瓦片目录，不要求预先运行 `geogrid`。低分辨率 mandatory 包通常只有 5 弧分，适合建立基线；需要精细地形影响时仍应准备更高分辨率静态数据。
