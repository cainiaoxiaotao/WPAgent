# PALM 驱动生成手册

本文用于检查 WRF→PALM、PALMPY 和 WRF4PALM 的驱动生成流程是否正确。

## 适用场景

当用户要求从 WRF 结果继续运行 PALM，或要求生成 PALM 驱动文件时，应使用本手册。

PALM 驱动一般分为：

| 驱动 | 后端 Skill | 作用 |
| --- | --- | --- |
| static driver | `palmpy-workflow` | 地形、建筑、土地利用、地表属性等静态信息。 |
| dynamic driver | `wrf4palm-workflow` | 来自 WRF 的气象边界和初始驱动。 |

## 推荐提示词

```text
继续当前 SimulationCase，基于已经验证通过的 WRF 输出生成 PALM static driver 和 dynamic driver。请先确认已有 wrfout、GIS 建筑数据、PALM 目标区域和投影，不要重新运行 WRF。static driver 使用 PALMPY，dynamic driver 使用 WRF4PALM。生成后请校验 driver contract，并登记 Artifact。
```

## 输入契约

生成驱动前必须确认：

| 输入 | 检查内容 |
| --- | --- |
| WRF 输出 | 已完成、可读、覆盖 PALM 时间范围。 |
| WRF 域 | 只选择一个覆盖 PALM 区域且分辨率最高的域。 |
| PALM 区域 | 位于所选 WRF 域内。 |
| GIS 建筑数据 | Shapefile 文件组完整，包括 `.shp`、`.dbf`、`.shx`、`.prj`。 |
| 投影 | 根据模拟区域选择，不固定为某个城市的 EPSG。 |
| PALM 网格 | `nx/ny/dx/dy` 与 static/dynamic driver 一致。 |

## static driver 流程

static driver 应按下面顺序执行：

1. 加载 `palm-driver-generation`。
2. 路由到 `palmpy-workflow`。
3. 使用 `generate_palmpy_config` 创建 `palmpy_config`。
4. 使用 `validate_palm_config` 校验并激活配置。
5. 使用 `upload_palm_data(config_version_id=...)` 上传绑定 GIS 输入。
6. 使用 `run_palmpy(input_artifact_ids=[...])` 运行。
7. 检查 static driver 是否存在、可读、覆盖区域完整。
8. 登记 static driver Artifact。

不得使用 `ssh_execute` 手写 `palmpy.ini` 或绕过上传和校验顺序。

## dynamic driver 流程

dynamic driver 应按下面顺序执行：

1. 加载 `palm-driver-generation`。
2. 路由到 `wrf4palm-workflow`。
3. 使用 `list_wrf_outputs_for_wrf4palm` 查找可用 WRF 输出。
4. 使用 `prepare_wrf4palm_data` 准备单一 WRF 域输入。
5. 使用 `generate_wrf4palm_config` 创建 `wrf4palm_config`。
6. 使用 `validate_palm_config` 校验并激活配置。
7. 使用 `run_wrf4palm(input_artifact_ids=[...])` 运行。
8. 检查 dynamic driver 时间范围、变量清单、非填充值和网格匹配。
9. 登记 dynamic driver Artifact。

不得把 d01～d04 混在一次 WRF4PALM 输入中。

## driver contract

static driver 和 dynamic driver 应满足同一套空间契约：

| 字段 | 要求 |
| --- | --- |
| 中心点 | 与 PALM 目标区域一致。 |
| 投影 | static/dynamic/PALM namelist 一致。 |
| `nx/ny` | 与 PALM 网格一致。 |
| `dx/dy` | 与 PALM 分辨率一致。 |
| `origin_z` | static driver 中的高度约定应传递给 dynamic driver。 |
| 时间范围 | dynamic driver 覆盖 PALM 模拟周期。 |
| 变量 | dynamic driver 含 U、V、W、T、P、QV 等必要变量。 |

## 常见问题

| 问题 | 处理方向 |
| --- | --- |
| WPAgent 又重新跑 WRF | 停止该路径，要求先查已有 WRF Artifact。 |
| dynamic driver 只有文件但变量为空 | 不能验收，回到 `wrf4palm-workflow`。 |
| static driver 可读但建筑缺失 | 检查 GIS 输入和 PALMPY 配置。 |
| EPSG 固定错误 | 根据区域经纬度重新选择投影。 |
| PALM 启动后缺 driver | 回到 Artifact 和远程运行目录检查。 |
