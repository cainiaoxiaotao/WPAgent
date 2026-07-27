# 保存与交接契约

## `save_namelist_config` 输入

- `project_id`、`conversation_id`、`simulation_case_id`、`workflow_step_id`：必须使用当前 Runtime 上下文中的真实 ID。
- `wps_content`：完整 `namelist.wps` 文本，不要传递 Markdown 代码块标记或参数摘要。WPS 第一阶段可以只传这个字段。
- `wrf_content`：完整 `namelist.input` 文本，不要传递 Markdown 代码块标记或参数摘要。WRF 第二阶段可以只传这个字段。
- `parent_wps_config_version_id`、`parent_wrf_config_version_id`：修改已有配置时分别传入对应父版本；首次生成留空。
- `generation_summary`：简要记录目标版本、domain、物理方案、FDDA、主要取舍、仍待校验的假设，以及 `execute_python` 返回的 domain 计算 JSON。
- `reference_files`：列出本次实际读取的模板、知识文件路径和官方网页 URL，不记录未实际读取的候选链接。

## 工具行为

工具只规整换行并写入文件，然后为实际传入的文件分别创建 `wps_namelist` 或 `wrf_namelist` ConfigVersion，各自关联一个 Artifact。工具不解析 namelist、不自动填值、不计算 domain、不执行校验。

## 输出处理

- domain 脚本未执行、`checks_passed` 不为 `true` 或仍有 error：不得调用保存工具。
- 保存失败：不完成生成 WorkflowStep，按错误路由到 `recovery-management`。
- 保存成功：记录实际返回的 `wps_config_version_id`、`wrf_config_version_id`、`wps_artifact_id` 和／或 `wrf_artifact_id`。
- 产物已由工具关联到当前 WorkflowStep，LLM 不直接编辑 Artifact 或 ConfigVersion JSON。
- WPS 第一阶段保存后加载 `wrf-namelist-validation`，只传 `wps_config_version_id` 校验 WPS。
- WRF 第二阶段保存后加载 `wrf-namelist-validation`，传同一个 WPS ConfigVersion ID 和新的 WRF ConfigVersion ID 成对校验。
- 校验失败后修改配置时，传入被拒绝的对应父版本 ID，创建新版本，不覆盖旧文件。
