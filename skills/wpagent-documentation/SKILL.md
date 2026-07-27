---
name: wpagent-documentation
description: WPAgent 产品文档、用户手册、设计文档、开发文档和运行手册写作 Skill。用于创建、重写、扩展或审查 `docs/` 下文档；将代码、Skill、Tool、生命周期、运行日志和真实产物转化为清晰、可维护、不过时的中文文档；需要生成结构图、流程图或文档图片时也使用本 Skill。禁止沿用旧 `job/session/plan/case` 文档概念，除非明确标注为历史概念。
requires_skills:
  - lifecycle-management
step_patterns:
  - read_file
  - list_files
  - search_text
  - publish_artifact
tool_groups:
  - file_control
  - knowledge
  - execution
---

# WPAgent Documentation

## 职责

编写和维护 WPAgent 正式文档。文档必须反映当前系统真实状态，服务用户运行实验、开发者修改系统、研究者理解设计和排错者复盘问题。

本 Skill 不负责修改 Runtime、Tool、Skill 业务逻辑。发现文档与代码不一致时，先指出差异；只有用户要求时才修改代码。

## 文档目录

正式文档只写入以下目录：

- `docs/user/`：用户使用指南。
- `docs/design/`：系统设计文档。
- `docs/dev/`：开发者文档。
- `docs/runbooks/`：运行和排错手册。
- `docs/assets/images/`：文档图片，图片中文字使用英文。

旧文档、备份文档和归档文档不得作为前端正式文档入口。不要把新文档写入 `docs/dev-bk/`、`docs/user-bk/` 或 `docs/archive/`。

## 分文件路由

根据任务读取对应参考文件：

- 写面向使用者的快速开始、配置、前端、CLI、WRF、PALM、优化或经验文档：读取 [用户文档写作](references/user-docs.md)。
- 写生命周期、动态 Skill、Tool、Artifact、优化闭环、恢复路由等设计说明：读取 [设计文档写作](references/design-docs.md)。
- 写 Runtime、API、前端、测试、日志、目录结构和二次开发文档：读取 [开发文档写作](references/dev-docs.md)。
- 写 WRF、FDDA、PALM、WRF4PALM、PALMPY、下载、验证和常见失败处理手册：读取 [Runbook 写作](references/runbooks.md)。
- 需要生成、插入或审查图片时：读取 [图示规范](references/diagram-guidelines.md)。
- 改写已有文档或审核文档是否过时时：读取 [文档审查清单](references/review-checklist.md)。

如果一次任务涉及多个文档类型，先读取最接近目标读者的文件，再读取图示或审查清单。

## 当前概念基线

正式文档必须使用当前生命周期术语：

- `Project`
- `Conversation`
- `SimulationCase`
- `WorkflowStep`
- `SoftwareRun`
- `ConfigVersion`
- `Artifact`
- `RuntimeContext`
- `AgentRun`
- `Trace`
- `DownloadRun`
- `ExternalRef`

不要把旧 `job`、旧 `session`、旧 `plan` 当作当前主概念。若为了迁移说明必须提到，明确写成“历史实现”或“旧概念”。

## 写作原则

- 先查真实代码、Skill、Tool、配置或日志，再写结论。
- 面向用户文档时优先写“怎么做”和“怎么看结果”，少讲内部实现。
- 面向设计文档时解释“为什么这样设计”和“边界在哪里”。
- 面向开发文档时写清“改哪个文件、入口在哪里、测试怎么跑”。
- 面向 Runbook 时写成可执行步骤、检查项和失败分支。
- 每篇文档都要有明确读者、使用场景、入口路径和下一步。
- 示例命令、路径、API 和字段必须能对应当前代码。
- 不写真实 API Key、真实密码、私有 token 或不该公开的服务器凭据。

## 图片规则

需要图片时，优先生成简洁技术图，放入 `docs/assets/images/`，并在 Markdown 中使用相对路径引用。图片中的文字统一使用英文；正文继续使用中文。

## 完成前检查

提交文档前至少检查：

1. 文档是否在正式目录下。
2. 链接和图片路径是否存在。
3. 是否仍包含旧概念且未说明历史背景。
4. 是否包含敏感信息。
5. 是否有可执行示例或真实路径依据。
6. 是否说明用户下一步该做什么。
