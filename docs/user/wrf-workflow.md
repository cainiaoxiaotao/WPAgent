# WRF 工作流

WRF 工作流用于中尺度天气和边界层模拟，可以独立产出 WRF 结果，也可以作为 WRF→PALM 的上游。

![Simulation Chains](../assets/images/simulation-chains.svg)

## 适用场景

- 运行某一区域的 WRF 模拟。
- 使用 ERA5 作为初始场和边界条件。
- 配置多层嵌套网格。
- 融合 CDWL 雷达、站点或其它观测数据。
- 生成 `wrfout`、验证结果、图表和报告。
- 为 PALM 准备动态驱动输入。

## 用户需要提供什么

尽量在任务中写清：

| 信息 | 示例 | 是否建议提供 |
|---|---|---|
| 区域 | 成都、北京、某城市中心区 | 必须 |
| 时间 | `2026-05-22 12:00 到 15:00 UTC` | 必须 |
| 中心点 | `30.54°N / 104.31°E` | 强烈建议 |
| 分辨率 | `27-9-3-1km` | 强烈建议 |
| 嵌套层数 | `4 层嵌套` | 强烈建议 |
| 最内层网格 | `约 30×30，可适当调整` | 可选 |
| 数据源 | ERA5、CDWL 雷达、站点 | 必须 |
| 输出目标 | wrfout、验证、图表、报告 | 建议 |
| 是否优化 | 先不优化或完成后优化 | 可选 |

## 推荐提示词

```text
做成都区域的 WRF 模拟，2026 年 5 月 22 日 12:00 到 15:00（UTC），4 层嵌套 27-9-3-1km，中心点 30.54°N / 104.31°E，最内层约 30×30 网格，可根据 WRF 嵌套规则适当调整。使用已有 ERA5 数据，并融合 data/sources/radar/209-1/20260522/ 下的 CDWL 雷达 CSV。请完成规划、数据准备、namelist、WPS、real.exe、wrf.exe、输出收集、L1/L2 验证、图表和报告。
```

如果只想先规划：

```text
先不要运行 WRF。请根据我的 WRF 需求创建 SimulationCase 和 WorkflowStep，检查缺少哪些输入，并说明下一步需要做什么。
```

如果中断后继续：

```text
继续当前 SimulationCase 的 WRF 流程，从最新未完成的 WorkflowStep 开始，不要重新创建案例，也不要重复下载已有 ERA5 数据。
```

## 标准阶段

| 阶段 | WPAgent 应做什么 | 成功标志 |
|---|---|---|
| 规划 | 创建 SimulationCase 和 WorkflowStep，记录目标和硬约束。 | 用户目标、时间、区域、分辨率和成功标准明确。 |
| 数据准备 | 检查 ERA5、雷达、GIS 或其它输入数据。 | 输入数据覆盖目标时间和区域，并登记 Artifact。 |
| namelist 生成 | 生成 `namelist.wps` 和 `namelist.input`。 | ConfigVersion 和配置 Artifact 已保存。 |
| namelist 校验 | 检查 domain、时间、垂直层、FDDA、参数合法性。 | 校验通过并激活配置。 |
| WPS | 运行 geogrid、ungrib、metgrid。 | `geo_em`、`met_em` 文件完整。 |
| real.exe | 生成初始条件和边界条件。 | `wrfinput` 和 `wrfbdy` 存在，无 fatal 错误。 |
| wrf.exe | 运行 WRF 主程序。 | 用户目标时段 wrfout 生成。 |
| 输出收集 | 下载 wrfout、日志和必要中间信息。 | 输出 Artifact 已登记。 |
| 验证 | 执行 L1／L2，按需执行 L3／L4。 | 完整性和物理合理性通过。 |
| 报告 | 生成图表和报告。 | 报告 Artifact 可打开。 |

## ERA5 数据

WPAgent 应优先复用已有 ERA5 数据，而不是每次重新下载。判断已有数据是否可用时，应检查：

- 文件是否存在。
- 时间覆盖是否满足模拟时段和 spin-up。
- 变量是否满足 WPS／WRF。
- 垂直层数是否与 `num_metgrid_levels` 匹配。

如果 ERA5 数据缺失或不完整，再进入下载流程。

## CDWL 雷达 FDDA

如果用户明确要求融合雷达数据，WPAgent 必须处理 FDDA，不应偷懒跳过。

FDDA 基本链路：

```text
radar CSV
→ local conversion
→ observation file
→ namelist FDDA settings
→ WRF run
→ FDDA effect check
```

注意：

- 雷达 CSV 处理应在本地完成，不要把处理脚本上传到远程服务器运行。
- 雷达时间必须覆盖目标同化时段。
- 如果雷达数据无法使用，应明确说明原因，而不是改成普通 WRF。

## Domain 设置

多层嵌套不能只凭直觉填写。WPAgent 应保证：

- 父子网格比例符合 WRF 约束。
- 子域位于父域内部。
- d04 覆盖用户目标区域。
- `i_parent_start` 和 `j_parent_start` 计算后通过 geo_em 坐标验证。
- 图片显示 domain 边界时，应验证四条边界都可见。

如果 domain 验证发现目标点偏离 d04，应先修复配置，不要继续推进正式运行。

## 输出验证

WRF 输出验证通常分为：

- L1：文件完整性、可读性、变量存在。
- L2：物理合理性，例如温度、气压、风速范围。
- L3：与 ERA5、站点或其它参考数据交叉验证。
- L4：用户自定义验证，例如雷达 FDDA 效果、局地风场结构、目标区域专项指标。

如果用户只要求主模拟结果，L1／L2 通过通常可以认为 WRF 主流程可闭环；L3／L4 和优化根据用户目标继续。

## 常见失败

| 现象 | 常见原因 | 应先做什么 |
|---|---|---|
| `geogrid` 失败 | WPS_GEOG 路径或 domain 配置问题。 | 检查 `wps_geog_dir` 和 `namelist.wps`。 |
| `metgrid` 失败 | ERA5 变量、时间或 VTable 问题。 | 检查输入文件和 metgrid 日志。 |
| `real.exe` 失败 | namelist 参数、垂直层、物理方案或 met_em 不匹配。 | 加载 recovery-management，查看 rsl 和 namelist。 |
| `wrf.exe` 失败 | CFL、物理方案、时间步长、输入异常。 | 查看 rsl.error、CFL 和最后输出时间。 |
| wrfout 缺失 | 运行未完成或输出频率不对。 | 查 SoftwareRun 和远程输出。 |
| 下载失败 | SSH、路径、状态或文件名转换问题。 | 查 collect 工具和 Artifact 记录。 |

## 成功标准

一次 WRF 主流程完成应满足：

- 用户目标时间和目标 domain 的 `wrfout` 已生成。
- 输出已下载到本地并登记为 Artifact。
- L1／L2 验证通过。
- 如果用户要求 FDDA，必须说明同化是否实际生效。
- 如果用户要求报告，报告 Artifact 已生成。
- 如果用户要求后续 PALM，WRF 输出满足 WRF4PALM 输入要求。

## 下一步

WRF 结果完成后，通常有三种选择：

1. 生成图表和正式报告。
2. 进入 [优化工作流](optimization-workflow.md)。
3. 继续 [WRF→PALM 工作流](wrf-to-palm-workflow.md)。
