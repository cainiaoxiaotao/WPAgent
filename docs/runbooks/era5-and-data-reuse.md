# ERA5 与已有数据复用手册

本文描述 WPAgent 在数据准备阶段应如何处理已有 ERA5、GIS、雷达和中间产物，避免重复下载和路径混乱。

## 适用场景

当用户已经下载过 ERA5，或当前 Project/SimulationCase 中已有可复用数据时，应使用本手册。

典型情况包括：

| 场景 | 期望行为 |
| --- | --- |
| 同一时间段重复运行 WRF | 优先复用已有 ERA5。 |
| 只修改 namelist 参数 | 不重复下载 ERA5。 |
| 只重新运行 `real.exe` 或 `wrf.exe` | 不重复运行 geogrid/ungrib/metgrid，除非配置改变。 |
| 运行 WRF4PALM | 优先使用已下载的 WRF 输出。 |
| 运行 PALM | 优先使用已有 GIS 和 driver 文件。 |

## 推荐提示词

```text
继续当前 SimulationCase，先检查本地和远程是否已有可复用的 ERA5、WPS 中间文件和 WRF 输出。只有在缺少目标时段或目标变量时才重新下载或重新生成，不要重复下载已经满足要求的数据。
```

## 数据查找顺序

WPAgent 应按以下顺序查找数据：

1. 当前 SimulationCase 已登记 Artifact。
2. 当前 Conversation 下同一 SimulationCase 的历史产物。
3. 当前 Project 下其它可复用 SimulationCase 的产物。
4. `data/sources/` 下用户提供或预置的数据。
5. 用户配置文件中声明的数据目录。
6. 远程项目目录中已有文件。
7. 仍缺失时，才触发下载。

## ERA5 成功判据

ERA5 数据是否可用，不应只看文件是否存在，还要检查：

| 检查项 | 说明 |
| --- | --- |
| 时间覆盖 | 必须覆盖模拟起止时间和 spin-up。 |
| 变量完整 | 2D 和 3D 必需变量要齐全。 |
| 垂直层数 | `num_metgrid_levels` 应由 ERA5/WPS 检查结果确定。 |
| 文件可读 | NetCDF 文件能正常打开。 |
| 路径可访问 | 本地工具和远程流程都能访问相应文件。 |

## 下载进度

下载 ERA5 或其它外部数据时，日志应按文件输出进度：

```text
[DOWNLOAD] source=ERA5 [█████░░░░░░░░░░░] 25.0% files=3/12 phase="3D"
```

如果下载 API 报错或余额不足，应保留当前进度，并提示用户恢复后继续，而不是重新开始全部流程。

## 常见问题

| 问题 | 原因 | 处理方向 |
| --- | --- | --- |
| 每次都重新下载 ERA5 | Artifact 复用逻辑或提示词不明确 | 先列已登记产物，再决定是否下载。 |
| 下载到系统临时目录 | 默认路径没有收敛到项目目录 | 所有临时文件应放在项目内的 `tmp` 或产物目录。 |
| 找 GIS 数据而不是 ERA5 | LLM 混淆数据类型 | 重新加载 `data-preparation` 并明确目标数据。 |
| `num_metgrid_levels` 错误 | 没有从 ERA5/WPS 检查结果回填 | namelist 生成后必须校验。 |
