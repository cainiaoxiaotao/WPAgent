# 生命周期模型

WPAgent 的记录层级如下：

```text
Project → Conversation
            ├→ Message
            ├→ AgentRun → Trace
            ├→ RuntimeContext
            └→ SimulationCase
                  ├→ WorkflowStep
                  ├→ ConfigVersion
                  ├→ SoftwareRun
                  ├→ DownloadRun
                  ├→ Artifact
                  └→ ExternalRef
```

- `Project`：研究或项目工作空间。
- `Conversation`：连续对话线程。
- `SimulationCase`：一次明确的数值模拟任务。
- `WorkflowStep`：SimulationCase 内的业务阶段；当前阶段由 `RuntimeContext.workflow_step_id` 指向。
- `SoftwareRun`：一次 WPS、WRF、PALM、PALMPY 或 WRF4PALM 软件运行，不等同于 WorkflowStep。
- `ConfigVersion`：不可变配置快照及其校验证据。
- `Artifact`：本地或远程文件、目录、URL 等产物登记。
- `DownloadRun`：一次后台数据下载任务。
- `ExternalRef`：下载订单、远程运行目录、调度任务等外部对象引用。
- `AgentRun`：一条用户消息触发的 Agent 后台运行；`Trace` 是其结构化事件流。
- `RuntimeContext`：当前案例、步骤、Skill 和 Tool Group 的运行时指针快照。

## 字段责任

### SimulationCase

- `title`：面向用户的任务名称。
- `objective`：用户原始目标和最终交付要求，是判断案例是否完成的首要依据。
- `lifecycle_status`：案例总状态，取值为 `planning`、`ready`、`running`、`blocked`、`failed`、`completed`、`cancelled`。
- `active_workflow_step_id`：当前正在推进或等待处理的 WorkflowStep，由步骤创建和完成后的自动切换维护。
- `metadata`：硬约束、成功标准、状态原因等不适合独立建字段的业务信息。

### WorkflowStep

- `order_index`：步骤稳定顺序，由创建代码自动生成。
- `title`、`description`：步骤名称和可验证的业务目标。
- `skill_refs`：规划时的可选提示，不作为 Runtime 动态加载依据。
- `lifecycle_status`、`status_reason`：当前业务阶段状态及可核查原因，由 LLM 按规则判断、代码校验保存。
- `depends_on_step_ids`：前置步骤；代码只会自动切换到依赖已完成或跳过的步骤。
- `input_artifact_ids`：本步骤真实使用的输入，SoftwareRun 绑定输入时自动补充。
- `output_artifact_ids`：本步骤真实产生的产物，Artifact 创建时自动补充。
- `started_at`、`completed_at`：进入 `running` 和终态时由代码维护。

### ConfigVersion

- `config_type`：配置用途，例如 `wps_namelist`、`wrf_namelist`、`palmpy_config`、`wrf4palm_config`、`palm_namelist`。
- `parent_config_version_id`：本版本直接修改自哪个旧版本；新建首版时为空。
- `lifecycle_status`：`draft → validating → validated → active → superseded`；校验失败为 `rejected`。
- `config_artifact_ids`：该版本的真实配置文件。
- `validation_artifact_ids`：该版本的校验报告，只追加不覆盖。

### SoftwareRun

- `software_name`、`description`：本次运行的软件及用途。
- `lifecycle_status`：`pending → running → completed/failed/cancelled`；重试必须新建 SoftwareRun。
- `config_version_ids`：本次运行实际使用的 active 配置版本。
- `input_artifact_ids`：配置文件、驱动场、强迫数据等实际输入。
- `output_artifact_ids`：远程或本地运行结果。
- `log_artifact_ids`：本次运行日志。
- `external_ref_ids`：远程运行目录、调度任务等外部引用。
- `started_at`、`completed_at`：运行开始和进入终态的时间。

### DownloadRun

- `source_type`、`source`：下载方式、数据源和请求参数。
- `lifecycle_status`：`pending → running → completed/failed`。
- `output_artifact_ids`：下载完成后自动登记的真实数据目录。
- `external_ref_ids`：底层下载服务任务 ID。

### Artifact

- `name`、`description`、`artifact_type`：可读名称、用途和业务类型。
- `workflow_step_id`：产生该产物的步骤；创建时自动写入该步骤的 `output_artifact_ids`。
- `locations`：真实位置，可为本地/远程文件、本地/远程目录或 URL。
- `lifecycle_status`：`registered`、`available`、`verified`、`missing`、`archived`。
- `source`：来源 Tool、ConfigVersion、SoftwareRun 或 DownloadRun ID。
- `metadata`：发布时生成的 `content_fingerprint`、文件清单、总大小、MIME、图片结构检查和类型专属证据。重新生成内容必须创建新 Artifact，不能刷新旧指纹。

### ExternalRef

- `ref_type`、`provider`：外部对象类别和提供方。
- `external_id`、`uri`：至少一个非空，用于重新定位外部对象。
- ExternalRef 不维护独立状态；对象状态由 SoftwareRun、DownloadRun 或 Trace 记录。

### RuntimeContext、AgentRun 与 Trace

- `RuntimeContext` 的案例、步骤、Skill 和 Tool Group 指针由 Runtime 自动持久化。
- `AgentRun.lifecycle_status` 由后台运行线程自动维护，LLM 不修改。
- `Trace` 记录 LLM、Tool、Skill、状态和压缩等事件，不替代业务生命周期记录。

读取或更新生命周期时，始终使用 Runtime 注入的 `project_id`、`conversation_id`、`simulation_case_id` 和 `workflow_step_id`。不要编造 ID，也不要把 Tool 调用、Skill 加载或 SoftwareRun 直接当作 WorkflowStep。

正式模型设计见 [生命周期说明](../../../docs/user/lifecycle.md)。
