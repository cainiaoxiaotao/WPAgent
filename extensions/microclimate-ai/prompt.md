# MicroClimateAI 模块设计草案

## 1．模块定位

MicroClimateAI 是 WPAgent V4 下的独立扩展模块，用于训练和使用两个微气象代理模型：

- 模型 A：根据 ERA5 和区域静态信息生成近似 WRF 的 1 km 气象数据，用于加速或替代 WRF。
- 模型 B：根据 PALM 动态驱动、静态驱动和运行配置生成近似 PALM 的高分辨率微气象数据，用于加速或替代 PALM。

两个模型可以独立训练和运行，也可以串联形成从 ERA5 到高分辨率微气象数据的 AI 生成流程。

该模块不属于 WPAgent 的 Skill 或 Tool，也不接入 WPAgent 的模拟生命周期。它可以独立运行，也可以通过 API 被 WPAgent、前端页面或其他程序调用。

## 2．模型与运行模式

### 模型 A

```text
ERA5＋地形＋土地利用＋区域和网格配置
→ 模型 A
→ 近似 WRF 的 1 km 气象数据
```

### 模型 B

```text
PALM 动态驱动＋静态驱动＋运行配置
→ 模型 B
→ 近似 PALM 的高分辨率微气象数据
```

### 串联运行

```text
ERA5＋区域静态信息
→ 模型 A
→ 近似 WRF 数据
→ WRF4PALM／PALMPY
→ PALM 动态驱动
→ 模型 B
→ 高分辨率微气象数据
```

支持以下三种运行模式：

```text
model_a
model_b
model_a_to_b
```

模型 A 和模型 B 分别支持数据准备、训练、评估和推理。串联模式主要用于端到端推理和整体效果评估。

## 3．运行方式

模块支持两种调用方式：

1. 独立运行：通过命令行或配置文件执行。
2. 外部调用：通过 API 创建任务，并查询任务状态和结果。

命令行和 API 使用相同的结构化参数，不分别维护业务规则。

模型训练和推理不依赖 LLM。没有 LLM API 时，模块仍应能够正常运行。

## 4．数据角色

### 模型 A 训练数据

| 角色 | 数据 |
|---|---|
| 输入 | ERA5 地面层、ERA5 高空层、地形、土地利用、`namelist.wps` 和 `namelist.input` |
| 真值 | 与输入时间和区域对应的 WRF 输出 |
| 辅助验证 | 雷达、气象站等观测数据 |

### 模型 B 训练数据

| 角色 | 数据 |
|---|---|
| 输入 | PALM 动态驱动、静态驱动、运行配置，以及该次运行实际使用的其他辅助输入 |
| 真值 | 由这些驱动和配置产生的 PALM 输出 |
| 辅助验证 | 雷达、气象站及其他微气象观测数据 |

雷达和气象站默认不作为训练真值。后续如需用于监督学习或误差订正，应在具体任务配置中明确说明。

## 5．数据选择

用户可以选择案例、日期、区域和数据角色，不要求使用某个案例中的全部数据。变量选择属于后续数据处理阶段。

所有选择条件统一表示为 `SelectionSpec`：

```json
{
  "model_type": "model_a",
  "task_type": "prepare_dataset",
  "simulation_case_ids": ["sim_xxx"],
  "start_time": "2026-07-16T00:00:00Z",
  "end_time": "2026-07-17T00:00:00Z",
  "input_data_types": ["era5_surface", "era5_pressure_level", "terrain", "landuse", "wps_namelist", "wrf_namelist"],
  "target_data_types": ["wrf_output"],
  "spatial_extent": null
}
```

前端控件、命令行和 API 最终都生成同一种 `SelectionSpec`。

自然语言可以作为可选入口。LLM 只负责将自然语言转换为 `SelectionSpec`，不直接选择文件或决定数据配对关系。

## 6．数据发现

模块从 WPAgent Artifact 和明确配置的外部目录发现数据，不扫描整个磁盘。

读取 WPAgent 数据时，应优先读取 SimulationCase 下的 `artifacts/registry.json`，再根据 Artifact 类型、来源、`locations` 和文件内部元数据建立数据索引。

文件类型识别按以下优先级执行：

```text
显式外部目录配置
→ WPAgent artifact_type
→ 文件内部元数据
→ 文件名提示
```

文件名和扩展名不能作为唯一依据。WRF 输出和 PALM 驱动都可能没有 `.nc` 后缀，文件名中的时间也可能不是文件包含的全部时间。

第一阶段的每个数据文件记录为一个 `DataAsset`，至少包含：

```text
数据类型
文件位置
所属案例和运行
时间范围
空间范围
分辨率和 domain
文件状态
```

本地文件通过完整性检查后才能进入后续流程。远程数据可以建立索引，但必须下载或挂载后才能用于训练。

目录型 Artifact 需要展开为具体文件，并保留共同的 `artifact_id`。不能根据某个测试案例的站点、日期、目录名或文件名建立公共规则。

## 7．数据匹配

数据匹配由确定性代码完成，不能依赖 LLM 猜测。匹配优先级为：

```text
SoftwareRun／Artifact 显式来源关系
→ 文件内部时间、空间和网格
→ 配置文件内容
→ 文件名提示
```

### 模型 A 的匹配

```text
ERA5 地面层＋ERA5 高空层＋地形＋土地利用＋WRF／WPS 配置
↔ 同时间、同区域的 WRF 输出
```

匹配步骤：

1. 按 `software_run_id` 汇总一次 WRF 运行的全部 `wrf_output`。
2. 读取文件内部的 `GRID_ID、DX、DY、XLAT、XLONG、Times`。
3. 选择 `DX／DY` 最小的最高分辨率 domain，不固定为 `d04`。
4. 使用文件内部 `Times` 确定真实时段，不以文件名时间代替。
5. 通过 `config_version_ids` 和 `input_artifact_ids` 找到对应的 `namelist.input` 与 `namelist.wps`。
6. ERA5 地面层和高空层的文件集合只需完整覆盖选定时段和目标 WRF domain，不要求 ERA5 时刻与高频 WRF 输出逐点一致；时间插值留到数据处理阶段。
7. 地形和土地利用必须共同覆盖目标 WRF domain。它们既可以是带 CRS 的 GIS 栅格，也可以是具有完整 `index` 和二进制瓦片的 WPS geog 数据集；配对阶段不要求运行 `geogrid`。
8. 一个文件包含多个日期时，只登记可用时间范围，具体时间切片留到数据处理阶段。

ERA5 地面层与高空层通过 GRIB／NetCDF 内部层类型区分，不能依赖 `2d_` 和 `3d_` 文件名。GIS 必须具有可解析的 CRS 和地理范围；缺少 CRS 时标记为 `unresolved`。

### 模型 B 的匹配

```text
PALM 动态驱动＋静态驱动＋运行配置
↔ 由这些输入产生的 PALM 输出
```

匹配步骤：

1. 按一次 PALM `software_run_id` 汇总文件。
2. 优先使用 `input_artifact_ids` 和 `output_artifact_ids` 找到驱动、配置和输出；下载运行包中的 `INPUT` 副本可作为本次运行输入的直接证据。
3. 比较静态驱动与输出的 `origin_lat、origin_lon、origin_x、origin_y`。动态驱动的原点属性不要求与二者完全相同，应结合显式运行来源和网格定义判断。
4. 比较动态驱动、静态驱动和输出的 `x、y` 网格范围与间距；`xu、yv、zw` 是交错网格，尺寸不同不视为冲突。
5. 将动态驱动的 `origin_time＋time` 转换成绝对时间，并检查其是否覆盖输出时段。
6. PALM 输出按 `_3d、_av_3d、_xy、_pr、_ts` 等子类型分别登记，不能混为一种目标数据。
7. 嵌套 domain 和重启分段分别记录，再依据内部时间组成连续输出集合。
8. `INPUT` 中除动态驱动、静态驱动和配置外的辐射、重启等文件登记为辅助输入，不应静默丢弃。

### 串联关系

串联运行必须记录：

```text
模型 A 版本
模型 A 输出
WRF4PALM／PALMPY 转换配置
生成的 PALM 驱动
模型 B 版本
模型 B 输出
```

如果一个文件包含多个日期，应按照文件内部时间坐标截取所需时段。

相同时段的不同 `SoftwareRun` 分别形成文件组。相同运行存在多个互相冲突的配置、缺少必需输入、时间无交集、空间不覆盖或文件不可读时，写入 `unresolved` 并说明原因。

文件配对结果分别保存为：

```text
model_a_file_groups.json
model_b_file_groups.json
```

上述正式文件只保存 `matched` 文件组。未成功匹配的候选项分别写入 `model_a_unresolved.json` 和 `model_b_unresolved.json`，用于补充数据和排错，但不计入可用数据组数量。

匹配成功后还要执行去重和版本选择。只有输入文件内容、时间范围、空间范围与目标网格等价的重复运行才属于同一版本组；不同 WRF／WPS namelist、不同 PALM 配置或不同驱动数据代表不同物理试验，必须分别保留。同一版本组优先保留输出最完整、输出数据量更大、完成时间更新的运行，其余记录写入 `model_a_superseded.json` 或 `model_b_superseded.json`。

正式文件组生成后、读取完整气象场之前，分别创建 `model_a_dataset_split.json` 和 `model_b_dataset_split.json`。同一 SimulationCase 必须属于同一数据集；不同案例如果模拟区域和时间同时重叠，也必须归入同一防泄漏单元。只有相互独立的单元才能分配到训练集、验证集和测试集。独立单元不足时应明确报告，不能随机拆分时间步或空间 patch 来凑齐比例。

一个文件组表示一段连续时段的一组输入文件和目标文件，不在本阶段读取气象变量或构建训练张量。

### 参考依据

- [ERA5 气压层数据](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-pressure-levels)
- [WRF 输出说明](https://www2.mmm.ucar.edu/wrf/site/documentation/users_guide/output.html)
- [PALM I/O 文件规范](https://docs.palm-model.org/25.10/Reference/LES_Model/IO-Files/)
- [PALM 静态驱动规范](https://docs.palm-model.org/25.04/Reference/LES_Model/IO-Files/Drivers/static/)
- [GDAL 栅格数据模型](https://gdal.org/en/stable/user/raster_data_model.html)

## 8．数据处理与数据集清单

匹配成功的数据进入后续处理，包括变量和单位统一、时间对齐、坐标转换、空间裁剪、Mask 生成及归一化统计。

不同案例可以保留不同网格大小。不能仅为了统一张量尺寸而直接缩放气象场，必须保留物理范围、投影、`dx`、`dy` 和原始网格信息。

模型 A 和模型 B 分别生成数据集清单：

```text
model_a_dataset_manifest.json
model_b_dataset_manifest.json
```

每条样本记录数据来源、输入文件、真值文件、时间、空间、变量、网格、质量状态和处理过程。训练程序只读取通过检查的数据集清单。

## 9．LLM 使用边界

数据发现、数据匹配、数据处理、训练、评估和推理不依赖 LLM。

LLM 只作为可选辅助能力，用于：

- 将自然语言需求转换成结构化参数。
- 解释数据缺失、冲突和质量检查结果。
- 对第三方变量名提出候选映射。
- 生成训练和评估结果的文字说明。

LLM 给出的映射和建议必须经过代码校验或人工确认，不能直接改变训练数据。

## 10．待审阅事项

1. 模型 A 输出完整 `wrfout`，还是只输出下游需要的变量。
2. 模型 A 第一版预测哪些二维和三维变量。
3. 模型 B 输出瞬时三维场，还是时间平均场和统计量。
4. 模型 B 第一版预测哪些变量和高度层。
5. 模型 A 输出如何转换成模型 B 所需的动态驱动。
6. 两个模型如何处理不同区域、网格大小和空间分辨率。
7. 训练集、验证集和测试集如何按区域、日期和案例划分。
8. 两个模型分别达到什么标准后才允许用于快速生成。
