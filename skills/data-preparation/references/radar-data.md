# 雷达数据

本文件用于 CDWL / lidar 雷达数据在 WRF 同化和 WRF/PALM 验证中的准备流程。

## 数据源

CDWL 激光雷达 PPI 扇面数据通过 `config/sources/radar/cdwl.yaml` 内置注册。公共原始数据默认放在 `data/sources/radar_csv/{station}/{date}/`，每个 CSV 文件对应一个方位角扫描，包含径向风速和反演水平风场。

常见字段：

- `data_dir`：CSV 文件目录。
- `station_lat` / `station_lon` / `station_alt`：站点位置。
- `height_interval`：输出高度层间隔，默认 50m。

## 两条使用通道

通道 A：WRF FDDA 同化。

```text
register_radar_source
→ convert_radar_to_obs
→ 交接 wrf-namelist-generation 启用 obs nudging
→ run_wrf 在 WPS 后根据 met_em + .obs 生成 OBS_DOMAIN*
→ real.exe / wrf.exe
→ 验证 WRF 日志确认观测被读入
```

当用户说“融合雷达数据”“雷达同化”“把雷达数据加入 WRF”或等价表达时，默认选择通道 A。不能把雷达数据仅作为后处理验证数据，除非用户明确表示只做验证。

通道 B：独立验证。

雷达数据作为 L3 交叉验证观测源，对比站点位置的模拟风廓线和实测风廓线，不参与同化。

## 触发条件

用户输入包含“雷达”“CDWL”“lidar”“同化风场”“雷达验证”等关键词时，在 `data-preparation` 对应的 `WorkflowStep` 中显式处理雷达数据。

## WRF FDDA 准备流程

1. 确认雷达原始数据目录存在，优先检查 `data/sources/radar_csv/{station}/{date}/` 或 `data/sources/radar_csv/`，列出文件数量、时间范围和文件格式。
2. 使用 `register_radar_source` 登记站点经纬度、高度、扫描类型和数据路径。
3. 使用 `convert_radar_to_obs` 将原始 CSV / PPI 数据转换为当前 `SimulationCase` 可追踪的 `.obs` 文件。
4. 检查 `.obs` 是否覆盖用户要求的融合时段。若用户要求 12:00 到 18:00，而观测只覆盖 12:00 到 13:00，应报告数据不足。
5. 将 `.obs` 和相关元数据登记为当前案例 Artifact。
6. 交接给 `wrf-namelist-generation`，要求启用 obs nudging / FDDA 参数。
7. 交接给 `wrf-execution`，要求按 [WRF 雷达 FDDA 跨阶段流程](../../simulation-planning/references/radar-fdda-workflow.md) 在 WPS 后、real.exe 前生成 `OBS_DOMAIN*`。
8. 执行后检查 WRF 日志是否确认观测被读入。

## FDDA 完成条件

- 原始雷达数据路径已确认，不能使用杜撰路径。
- 雷达观测时段、站点位置、高度层和变量含义已确认。
- 当前 `SimulationCase` 下已生成可追踪的 `.obs` 文件；如果 WPS 已完成，则还应生成 `OBS_DOMAIN*`。
- 缺失文件、时间覆盖不足或格式错误时，当前数据准备步骤不能标记为完成。

## 当前案例产物约束

- `convert_radar_to_obs` 失败时，不能把公共数据目录或历史案例中的 `radar_*.obs` 当成本次成功产物。
- 只有以下 `.obs` 可以作为当前 FDDA 输入：本次 `convert_radar_to_obs` 返回 `status="ok"`，且返回的 `coverage.ok=true`，并且 `output_dir` 指向当前 `SimulationCase` 目录。
- 如果目录中已有旧的 `radar_*.obs`，只能作为诊断参考，不能用于完成当前 `WorkflowStep`。
- 如果工具返回 `coverage.ok=false`、`status="failed"` 或缺少目标时段覆盖信息，当前数据准备步骤必须保持 `blocked`，并加载 `recovery-management` 说明需要修复转换或补充数据。

## 工具

- `register_radar_source`：注册雷达数据目录和站点元数据。
- `convert_radar_to_obs`：将 PPI / CSV 数据转换为内部风廓线或 OBS 输入格式。
- `prepare_radar_obsgrid`：准备 OBSGRID 所需输入。
- `save_namelist_config`：后续 namelist `WorkflowStep` 由 LLM 生成完整配置文本后保存；不在 data-preparation 步骤直接生成。
- `validate_output`：后续输出验证 `WorkflowStep` 可使用 radar / custom 观测进行交叉验证。

## 注意事项

- 不触发雷达关键词时，雷达分支默认关闭，不能对普通 WRF/PALM 流程产生副作用。
- 旧的平铺雷达目录不再作为默认雷达数据源；新数据和 FTP 下载数据统一进入 `data/sources/radar_csv/{station}/{date}/`。
- 同化和验证是两条独立通道；没有启用同化时，也可以用雷达做独立验证。
- 如果观测文件缺失、气压插值失败或 OBS 文件无效，应标记数据准备失败，不要继续伪装为可同化数据。
- 启用 FDDA 的具体 namelist 参数由 `wrf-namelist-generation` 处理，当前 `WorkflowStep` 只准备和登记数据。
