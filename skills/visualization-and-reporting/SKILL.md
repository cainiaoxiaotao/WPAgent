---
name: visualization-and-reporting
description: 可视化和报告 — 基于已验证的 WRF/PALM 输出生成可追踪图表、分析结论和报告 Artifact
requires_skills:
  - lifecycle-management
step_patterns:
  - generate_plots
  - generate_simulation_report
  - execute_python
  - publish_artifact
  - read_file
  - extract_metrics
tool_groups:
  - plot
  - knowledge
---

## 职责

将已验证的模拟输出转化为可审查、可复现、可解释的图表和报告。输出必须围绕用户原始目标，而不是围绕模型实际计算了什么随意展开。

本 Skill 不负责补跑 WRF/PALM，不负责替代输出验证。如果验证未完成或验证结论不满足用户硬约束，只能生成诊断图或问题说明，不能生成“正式成功报告”。

## 分文件

- 判断是否可以进入可视化、该画什么、是否需要补验证时，读取 [可视化路由](references/visualization-routing.md)。
- 处理 WRF 输出图表时，读取 [WRF 绘图流程](references/wrf-plot-workflow.md)。
- 处理 PALM 输出图表时，读取 [PALM 绘图流程](references/palm-plot-workflow.md)。
- 编写结果报告、组织结论、区分正式报告和诊断报告时，读取 [报告写作](references/report-writing.md)。
- 登记图表、报告和更新 WorkflowStep/SimulationCase 时，读取 [产物与生命周期](references/artifact-and-lifecycle.md)。
- 编写具体 Python 绘图代码、选择色标或处理图片展示路径时，读取 [绘图指导](references/plotting-guidance.md)。

## 进入条件

标准模拟通常在 `simulation-optimization` 完成且用户决定接受当前结果后进入。用户单独要求查看已有结果时，也可以直接进入本 Skill。

进入后必须先确认：

1. 当前 `RuntimeContext` 指向正确的 `SimulationCase` 和 `visualization-and-reporting` WorkflowStep。
2. 当前案例存在已验证的输出 Artifact，例如 `wrf_output` 或 `palm_output`。
3. 输出验证步骤的 L1/L2 基础验证已完成；如果用户或下游流程要求 L3/L4，还要确认对应状态并在报告中保留限制。
4. 图表和报告目标来自 `SimulationCase.objective`、`metadata.success_criteria` 或用户当前明确要求。

## 强制规则

- 只使用当前 `SimulationCase` 下的 Artifact，不凭记忆、旧日志或相似目录猜路径。
- 所有 wrfout 输入从 Artifact.locations 解析；不得用 software_run_id、远程目录名或时间字符串自行拼接本地路径。
- 优先使用本地已下载输出；不要直接读取远程运行目录制作正式图表。
- 图表标题和图注必须写清变量、单位、时间、domain、数据来源和是否属于用户目标范围。
- 如果展示 spin-up、父域或计算扩展范围，必须标注为“计算范围”或“扩展时间”，不能冒充用户目标结果。
- 所有报告必须能追溯到输入 Artifact、图表文件、验证结果和当前 WorkflowStep。
- `execute_python` 只产生工作文件；每张需要展示或保留的图片、表格和分析结果都必须随后调用 `publish_artifact`。最终回复只能引用返回的 `content_urls`，不得引用裸路径或自行拼写 `/api/media/...`。
- 图表或报告生成失败时，加载 `recovery-management`，不要把失败包装成成功结论。

## 工具

- `generate_plots`：查询和推荐可用图种，获取绘图提示。
- `extract_metrics`：提取 WRF 基础指标，用于报告摘要或图表选择。
- `execute_python`：执行本地分析和绘图代码。
- `publish_artifact`：把当前案例工作目录中的图表、摘要和脚本发布为不可覆盖的 Artifact，并返回稳定内容 URL。
- `read_file`：读取报告草稿、小型 JSON、验证报告或绘图结果。
- `generate_simulation_report`：生成并登记 Markdown 报告 Artifact。
- `update_workflow_step_status`：由 `lifecycle-management` 提供，用于更新当前 WorkflowStep 和必要时更新 SimulationCase。

## 完成条件

`visualization-and-reporting` 进入 `completed` 的最低条件：

1. 用户要求的图表或报告已经生成。
2. 报告 Artifact 已登记，且报告中引用了使用的输出 Artifact 和图表路径。
3. 若用户明确要求某类图表，不能只返回文字摘要。
4. 若该报告是用户最终交付目标，只有确认用户原始要求全部满足时，才可把 `SimulationCase` 更新为 `completed`。
