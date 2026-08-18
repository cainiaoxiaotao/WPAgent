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
2. 使用 `register_radar_source` 获取目录内全部站点的 ID、经纬度、高度、文件数量、源时区、UTC 起止时间和可用 UTC 日期。不能用第一个 CSV 代表整个目录。
3. 根据当前案例的实际空间范围、已确认 UTC 时段和用户明确站点选择，确定候选站点集合：
   - 用户明确指定站点时，只使用指定站点。
   - 用户提供多站点根目录但未指定站点时，默认保留位于当前模拟域内且目标时段有数据的全部站点。
   - 无法确定模拟域或时区时先澄清，不要任意选择“主站点”。
4. 转换前先查找可复用 `.obs`：
   - 先查当前 `SimulationCase` 已有 `radar_obs` Artifact。
   - 再查当前 `Conversation` 下其它 `SimulationCase` 的 `radar_obs` Artifact。
   - 再查当前 `Project` 下其它 `Conversation`，最后可查其它 `Project` 中已登记的 `radar_obs` Artifact。
   - 可用文件通常位于 `data/projects/*/conversations/*/simulation_cases/*/artifacts/radar_obs/` 或相关 Artifact 记录指向的位置。
   - 只能复用 CSV / PPI → little_r `.obs` 这一阶段的结果；`OBS_DOMAIN*` 依赖本次 WRF 网格、`met_em`、垂直层和目标 domain，原则上每次运行都应重新生成。
5. 复用 `.obs` 前必须逐项核对：
   - 原始雷达数据源路径或数据集标识一致，不能把不同批次或不同来源的数据混用。
   - 站点集合满足当前空间范围和用户指定站点；允许历史 `.obs` 覆盖更多站点，但不能缺少当前要求的站点。
   - `.obs` 的 UTC 时间覆盖包含当前模拟需要的雷达同化时段；允许覆盖更长时段，但不能用其它月份、其它日期或不连续时段替代缺失时段。
   - 转换参数兼容当前任务，例如源时区、高度层间隔、QC 规则、变量含义、输出格式和同化用途。
   - 复用后必须把该 `.obs` 登记或关联为当前 `SimulationCase` 的可追踪 Artifact，并记录来源 `project_id`、`conversation_id`、`simulation_case_id` 和原始 Artifact ID。
6. 如果找到可复用 `.obs`，不要再调用 `convert_radar_to_obs`；直接进入覆盖检查和后续交接。
7. 找不到可复用 `.obs` 时，转换前执行时间覆盖预检：
   - 将用户目标时段保持为 UTC，不得用雷达文件名时区改写。
   - 检查候选站点合并后的最早时间、最晚时间和目标区间涉及的每个 UTC 日期。
   - 单站点覆盖不足可以保留为诊断信息；所有候选站点合并后仍缺日期或边界时段时，当前流程必须阻塞。
   - 明确列出缺失 UTC 日期、可用 UTC 日期、候选站点和被空间范围排除的站点。
   - 目标时段之外的数据只允许被过滤，不能替代缺失时段。例如 5 月数据不足时，不得加入 7 月数据。
8. 预检通过后，使用 `convert_radar_to_obs` 将筛选后的 CSV / PPI 数据转换为当前 `SimulationCase` 可追踪的 `.obs` 文件。多站点输入应传入根目录，并使用 `station_ids`、`domain_bbox` 和 UTC `time_start/time_end` 表达筛选条件。
9. 再检查整体和各站点 `.obs` 的实际时间覆盖，明确保留、缺失和被过滤的站点。后置检查失败时不得登记可用 Artifact，也不得保留本次不完整输出。
10. 将通过覆盖检查的 `.obs` 和相关元数据登记为当前案例 Artifact。
11. 交接给 `wrf-namelist-generation`，要求启用 obs nudging / FDDA 参数。
12. 交接给 `wrf-execution`，要求按 [WRF 雷达 FDDA 跨阶段流程](../../simulation-planning/references/radar-fdda-workflow.md) 在 WPS 后、real.exe 前生成 `OBS_DOMAIN*`。
13. 执行后检查 WRF 日志是否确认观测被读入。

## FDDA 完成条件

- 原始雷达数据路径已确认，不能使用杜撰路径。
- 雷达观测时段、站点位置、高度层和变量含义已确认。
- 已记录用户时区、雷达源时区和转换后的 UTC 时段；雷达源时区不得用于改写模拟时段。
- 多站点目录已完成站点清单和空间／时间筛选，没有默认选取第一个目录。
- 目标 UTC 时段涉及的日期与边界时间均有观测；如有缺口，已停止转换并向用户报告，未使用其他日期替代。
- 当前 `SimulationCase` 下已生成可追踪的 `.obs` 文件；如果 WPS 已完成，则还应生成 `OBS_DOMAIN*`。
- 缺失文件、时间覆盖不足或格式错误时，当前数据准备步骤不能标记为完成。

## 当前案例产物约束

- `convert_radar_to_obs` 失败时，不能把公共数据目录或历史案例中的 `radar_*.obs` 当成本次成功产物，除非它已经在转换前完成“可复用 `.obs`”核对并登记为当前案例 Artifact。
- 以下 `.obs` 可以作为当前 FDDA 输入：本次 `convert_radar_to_obs` 返回 `status="ok"` 且 `coverage.ok=true`；或历史 `radar_obs` Artifact 已通过原始数据源、站点集合、UTC 时间覆盖、空间覆盖和转换参数核对，并已关联到当前 `SimulationCase`。
- 如果当前案例目录中已有旧的 `radar_*.obs`，但缺少 Artifact 记录或覆盖核对，只能作为诊断参考，不能用于完成当前 `WorkflowStep`。
- 如果工具返回 `coverage.ok=false`、`status="failed"` 或缺少目标时段覆盖信息，当前数据准备步骤必须保持 `blocked`，并加载 `recovery-management` 说明需要修复转换或补充数据。

## 工具

- `register_radar_source`：注册雷达数据目录，并返回全部站点清单和源时间范围。
- `convert_radar_to_obs`：将 PPI / CSV 数据转换为内部风廓线或 OBS 输入格式；支持 `station_ids`、`domain_bbox`、`source_timezone` 和 UTC 时间筛选。
- `prepare_radar_obsgrid`：准备 OBSGRID 所需输入。
- `save_namelist_config`：后续 namelist `WorkflowStep` 由 LLM 生成完整配置文本后保存；不在 data-preparation 步骤直接生成。
- `validate_output`：后续输出验证 `WorkflowStep` 可使用 radar / custom 观测进行交叉验证。

## 注意事项

- 不触发雷达关键词时，雷达分支默认关闭，不能对普通 WRF/PALM 流程产生副作用。
- 旧的平铺雷达目录不再作为默认雷达数据源；新数据和 FTP 下载数据统一进入 `data/sources/radar_csv/{station}/{date}/`。
- 同化和验证是两条独立通道；没有启用同化时，也可以用雷达做独立验证。
- 如果观测文件缺失、气压插值失败或 OBS 文件无效，应标记数据准备失败，不要继续伪装为可同化数据。
- 启用 FDDA 的具体 namelist 参数由 `wrf-namelist-generation` 处理，当前 `WorkflowStep` 只准备和登记数据。
