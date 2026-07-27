# WRF 失败诊断手册

本文用于判断 WRF 运行失败时，WPAgent 是否按正确证据链恢复，而不是靠猜测反复改 namelist。

## 适用场景

出现以下情况时，应使用本手册：

| 现象 | 说明 |
| --- | --- |
| `real.exe` 失败 | 初始场、边界场、namelist 或输入数据可能有问题。 |
| `wrf.exe` 失败 | 可能是物理方案、数值稳定、输入文件、并行或环境问题。 |
| `rsl.error.*` 出现 FATAL | 必须读取具体 FATAL 文本。 |
| 输出不完整 | 目标时段、目标域或变量缺失。 |
| 验证报错 | 需要区分工具 bug、尺度不匹配和模拟结果问题。 |

## 推荐提示词

```text
当前 WRF 步骤失败。请加载 recovery-management，并读取 WRF 恢复相关提示词。不要重新规划整个任务，也不要直接猜参数。请先收集本次 SoftwareRun 的运行目录、namelist、rsl.error/rsl.out、wrfout/met_em/wrfinput 文件清单和最近一次工具返回，再判断根因，修复后只重试失败步骤。
```

## 证据读取顺序

诊断时应按下面顺序取证：

1. 当前 `SimulationCase` 和 `WorkflowStep`。
2. 当前失败的 `SoftwareRun`。
3. 当前激活的 `ConfigVersion`。
4. 运行目录中的 `namelist.wps` 和 `namelist.input`。
5. `rsl.error.0000`、`rsl.out.0000` 和最新日志尾部。
6. `geo_em`、`met_em`、`wrfinput`、`wrfbdy`、`wrfout` 文件清单。
7. 工具返回的 `recommended_next_skill` 或 `runtime_next_step_hint`。

没有读到这些证据前，不应修改物理参数。

## 错误归因

| 错误类别 | 典型证据 | 恢复方向 |
| --- | --- | --- |
| 输入文件缺失 | `Cannot open file`、`does not exist` | 回到数据准备或 WPS 产物检查。 |
| namelist 参数非法 | `Unknown namelist option`、Registry 不支持 | 查官方文档或本地 Registry，删除或替换非法参数。 |
| 嵌套域错误 | d03/d04 位置偏移、边界不完整 | 回到 namelist 生成和 domain 校验。 |
| 垂直层数错误 | `num_metgrid_levels` 与 met_em 不一致 | 根据 WPS/ERA5 检查结果回填。 |
| 数值不稳定 | CFL、NaN、blow-up | 检查时间步长、物理方案、地形、边界层设置。 |
| FDDA 证据不足 | WRF 已结束但观测摄入无法确认 | 记为警告或 unconfirmed，不能直接判定软件运行失败。 |
| 验证工具异常 | Python 变量未定义、脚本异常 | 修复验证工具或转入补充验证，不把模拟判定为失败。 |

## namelist 修改规则

WRF 失败后修改 namelist 必须遵守：

| 规则 | 说明 |
| --- | --- |
| 先定位，再修改 | 修改必须对应明确日志证据。 |
| 只改最小集合 | 不要一次性改一堆无关参数。 |
| 不添加未知参数 | 没查到当前 WRF 支持前，不添加参数。 |
| 创建新 ConfigVersion | 不覆盖旧版本配置。 |
| 修改后重新校验 | 通过 namelist 校验后再运行。 |

## 什么时候继续

可以继续的情况：

| 情况 | 下一步 |
| --- | --- |
| real.exe 修复成功 | 继续 wrf.exe。 |
| wrf.exe 修复成功 | 收集 wrfout 并验证。 |
| WRF 成功但 FDDA 证据不完整 | 收集结果，标记警告，后续补充验证。 |
| 验证工具 bug | 修复验证工具或转 L4 补充验证。 |

## 什么时候停止

应停止并向用户说明的情况：

| 情况 | 说明 |
| --- | --- |
| 用户目标不可满足 | 数据时间、分辨率或区域本身不支持。 |
| 需要降级 | 例如关闭 FDDA、降低分辨率、缩短时间。 |
| 同类错误多次失败 | 达到重试上限后不能无限循环。 |
| 缺少权限或服务不可用 | 远程服务器、下载服务或 API 不可用。 |
