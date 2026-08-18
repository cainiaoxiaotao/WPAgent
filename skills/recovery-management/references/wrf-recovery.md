# WRF 恢复

本文件用于 WRF 运行失败、WRF 输出验证失败、rsl 日志异常或用户目标未满足后的诊断和修复决策。

## 触发条件

以下任一情况触发 WRF 恢复：

- `run_wrf`、`check_wrf_job`、`real.exe` 或 `wrf.exe` 报告失败。
- `wrf-output-validation` 的 L1/L2 基础 gate 不通过，或 L3 扩展验证异常需要诊断。
- rsl 日志出现 FATAL、CFL、NaN、Inf 或持续异常信号。
- 输出文件缺失、时间范围不足、domain 缺失或不满足用户硬约束。
- `check_requirement` 表明用户需求未满足。

## 诊断前置规则

诊断前必须读取当前 `SimulationCase.metadata.hard_constraints` 和 `forbidden_downgrades`。修复建议不能默认关闭用户要求的能力。

如果用户要求 FDDA / 雷达融合，不能自动改成普通 WRF；如果用户要求完整 WRF，不能把 WPS-only 或 met_em 生成说成完成。

修改 `namelist.input` 前必须先给出证据来源。新增或修改参数必须来自以下至少一种来源：本地官方模板、已读取的成功案例、知识库条目、NCAR 官方文档或 `wrf-model/WRF` 官方仓库。只有错误日志中出现某个字段名，不等于可以直接把该字段写入 namelist。

使用 `apply_changes` 修复参数时必须按工具状态继续：`applied` 表示普通参数候选可以进入后续保存与校验；`requires_regeneration` 表示 domain／投影结构需要加载 `wrf-namelist-generation` 并创建新的完整 ConfigVersion，不能继续原地修改；`rejected` 表示触及用户约束或环境绑定，必须先核对用户要求。三种状态都不能跳过 namelist 校验。

`nproc_x`、`nproc_y`、`comm_start`、`nest_pes_x`、`nest_pes_y` 等 MPI／嵌套通信参数默认归运行层处理，不得凭推理手动写入。若确需修改，必须先查到目标 WRF 版本的官方依据或当前服务器成功案例，并说明该参数为什么对本次运行是必要的。

同一 `WorkflowStep` 下 WRF real 模式连续失败后，不允许继续凭猜测修改 namelist 并重跑。继续重试前必须先满足以下条件：

- 已读取最近一次失败的 `rsl.error.0000` / `rsl.out.0000`，并在回复中引用关键错误行。
- 已用 `diagnose_rsl_log`、`search_knowledge` 或 `web_search` / `fetch_webpage` 查证错误含义。
- 如果要新增或修改 namelist 参数，必须说明参数来源、适用 WRF 版本和为什么本次需要它。
- 如果无法给出证据，停止重试，把当前 `WorkflowStep` 标记为 `blocked`，向用户报告阻塞原因和下一步需要的人工信息。

知识库 topic 不确定时先调用 `search_knowledge`，再使用搜索结果中的准确 topic 调用 `query_knowledge`。不要把完整错误描述、自然语言问题或经验标题直接作为 topic。

## 证据收集

优先收集这些证据：

- `rsl.error.0000` 和 `rsl.out.0000`。
- `namelist.input`。
- 最近的 run manifest、execution preflight report 和工具返回内容。
- 失败的 validation report。
- 调度器 stdout/stderr。
- 远程运行目录、关键输出文件和本地归档 artifact。

遇到 rsl FATAL、`does not exist`、`Cannot open file`、`No such file or directory` 或陌生命名错误时，先读取 [WRF FATAL 诊断](wrf-fatal-diagnosis.md)，不要直接修改物理方案、时间步或新增 namelist 参数。

## 失败位置识别

判断失败发生在哪个 `WorkflowStep` 或软件子过程：

- `namelist_generation`
- `namelist_validation`
- `execution_preflight`
- `submission`
- `geogrid`
- `ungrib`
- `metgrid`
- `real`
- `wrf`
- `output_collection`
- `output_validation`

## 常见诊断方向

- CFL 崩溃：减小 `time_step`，检查网格、嵌套和物理方案。
- NaN / Inf：检查数值稳定性、输入数据质量和物理方案。
- FATAL 信号：根据 rsl 中的具体错误定位。
- 运行目录缺文件：检查本次 `runs/{software_run_id}/wrf`、`WRF/run` 静态依赖和条件依赖；不要优先修改 namelist 物理参数。
- geogrid 失败：检查地理数据路径、domain 范围和格式。
- ungrib 失败：检查 GRIB 数据、VTable 和时间覆盖。
- real.exe 失败：检查 met_em、namelist 时间、垂直层和输入路径一致性。
- real.exe 报告输入垂直层数与 `num_metgrid_levels` 不一致：以当前 `met_em` 的真实维度为证据，只修正 `num_metgrid_levels`，保留有效 WPS 输出和 `e_vert`。`e_vert` 是 WRF eta 层数，可以大于 `num_metgrid_levels`，不得将两者强行设成相同或要求前者小于后者。修复必须保存为新的 WRF ConfigVersion；已有 WPS ConfigVersion 可以复用。
- `ERROR while reading namelist`：`Maybe here?` 只表示解析器发现错误的
  附近位置，不代表参数不受支持。先用 `diagnose_rsl_log` 取得原始错误，再查
  目标 WRF Registry／README 的参数类型和单位。若是 FDDA 配置，加载
  `wrf-namelist-generation` 并读取其 FDDA 规则，创建新的 ConfigVersion，
  通过校验后才能重跑；不得删除用户要求的 FDDA 参数来绕过解析错误。
- wrf.exe 失败：检查 CFL、MPI、内存、磁盘、物理方案和 FDDA 输入。
- NetCDF / HDF5 错误：检查 io_form、库环境和输出文件完整性。
- 输出异常：回到 `wrf-output-validation` 提供的失败 gate 和变量。
- 数据缺失：回到 `data-preparation`，不要伪装成 WRF 技术错误。

## 处理流程

```text
WRF 失败或质量门不通过
→ 将当前 WorkflowStep 标记为 failed 或 blocked
→ 收集日志、namelist、validation report 和 artifact
→ 区分数据问题、配置问题、数值问题、资源问题、收集问题
→ 查询知识库中的相似失败模式
→ 若修复需要新增或修改 namelist 参数，先查证官方资料或成功案例
→ 若同类 WRF real 失败已连续出现，先停止重跑并形成证据链
→ 生成诊断结论、置信度和修复建议
→ 需要重试时进入 WRF 重试提示词
→ 回到合适 WorkflowStep
```

## 可用工具

- `diagnose_failure`：自动诊断失败原因。
- `diagnose_rsl_log`：分析 rsl 日志。
- `get_qloop_status`：读取 Q-Loop 调试日志。
- `search_knowledge`：查询历史修复经验。
- `update_workflow_step_status`：记录原步骤的阻塞、恢复或不可恢复结论。
- 修复配置后重新调用 `run_wrf`；重试必须创建新的 `SoftwareRun`，不得覆盖失败记录。

## 禁止自动降级

诊断可以提出降级方案，但不得直接执行降级。以下修复必须先征得用户确认：

- 关闭 FDDA / obs nudging。
- 降低目标分辨率。
- 缩短用户要求的输出时段。
- 跳过用户要求的 domain。
- 将完整 WRF 改为 WPS-only。

如果保留原目标有修复路径，应优先给出原目标修复方案。

## 记录要求

- 每次修复必须记录参数变化、理由、证据和回退 `WorkflowStep`。
- 诊断报告必须说明当前失败是否影响用户硬约束。
- 不自动无限重试；同类错误连续失败时，应停止并向用户说明。
- 不得把“我认为”“通常可以”“应该有效”作为 namelist 修改依据；没有证据就不要改参数。
