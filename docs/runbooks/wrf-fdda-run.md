# WRF + 雷达 FDDA 运行手册

本文描述使用 CDWL 激光雷达数据进行 WRF FDDA 同化的运行流程。

## 适用场景

用户明确说到以下需求时，应使用本手册：

| 用户表达 | 含义 |
| --- | --- |
| 使用 CDWL 激光雷达数据 | 默认需要把雷达数据纳入模拟。 |
| 融合雷达数据 | 默认走 FDDA，除非用户指定其它同化方法。 |
| 希望改善风场 | 雷达同化通常应进入候选方案。 |
| 对边界层风廓线更关注 | 需要重点检查雷达时空覆盖和同化范围。 |

## 推荐提示词

```text
继续当前 SimulationCase，使用 CDWL 激光雷达数据进行 WRF FDDA 同化。雷达 CSV 在 data/sources/radar_csv/{station}/{date}/。请先检查雷达文件、时间覆盖和列名，转换为 WRF 可用观测文件，再生成包含 FDDA 设置的 namelist，运行 WPS/WRF，下载结果并验证同化是否实际生效。
```

## 应加载 Skill

| 阶段 | Skill |
| --- | --- |
| 任务规划和 FDDA 路由 | `simulation-planning` |
| 雷达数据检查和转换 | `data-preparation` |
| WRF namelist 生成 | `wrf-namelist-generation` |
| WRF namelist 校验 | `wrf-namelist-validation` |
| 执行和监控 | `wrf-execution`、`wrf-job-monitoring` |
| 输出收集和验证 | `wrf-output-collection`、`wrf-output-validation` |
| 失败处理 | `recovery-management` |

`simulation-planning` 中的 FDDA 参考流程应说明：雷达 CSV 到观测文件的处理在本地完成，不应把本地处理脚本上传到远程服务器临时执行。

## 关键检查

| 检查项 | 说明 |
| --- | --- |
| 雷达时间覆盖 | 必须覆盖用户关心时段，或明确说明缺口。 |
| 雷达空间位置 | 必须落在目标域内，尤其是启用 FDDA 的内层域。 |
| CSV 列名 | 需要识别高度、风速、风向、时间等字段。 |
| 观测文件格式 | 转换后的 `.obs` 或等价文件必须能被 WRF 读取。 |
| FDDA 参数 | 只添加当前 WRF 支持的参数。 |
| 同化域 | 默认只对用户关心的高分辨率域启用。 |

## 成功判据

FDDA 运行不能只看 `wrf.exe` 是否结束，还要确认：

| 判据 | 说明 |
| --- | --- |
| `wrfout` 存在 | 模拟完成并产生目标时段输出。 |
| FDDA 输入被使用 | 日志或运行目录能证明观测文件进入流程。 |
| L1/L2 通过 | 基础完整性和物理范围检查通过。 |
| 与雷达对比有记录 | 至少说明雷达覆盖时段内风场误差或趋势。 |

如果 `wrf.exe` 成功但 FDDA 诊断脚本失败，不应直接判定整个 SoftwareRun 失败；应登记为 `completed_with_warnings` 或等价警告状态，并继续收集结果。

## 常见问题

| 问题 | 处理方向 |
| --- | --- |
| 雷达数据没有被真正使用 | 检查观测文件路径、namelist 参数和运行目录。 |
| namelist 加了不存在参数 | 查询 WRF 官方文档或本地 Registry，不要凭经验增加参数。 |
| 同化后结果变差 | 进入 `simulation-optimization`，建立假设卡，而不是盲目调参。 |
| 雷达与 WRF 网格不匹配 | 先做时空对齐，必要时插值或按代表性误差处理。 |
