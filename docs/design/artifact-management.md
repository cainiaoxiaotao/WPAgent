# Artifact 管理

Artifact 是 WPAgent 的长期证据层。它把配置、数据、输出、图表、报告、日志和优化包登记为可追踪产物，避免结果只存在于远程临时目录或对话文本中。

![Artifact Flow](../assets/images/artifact-flow.svg)

## 设计目标

- 所有重要产物都可追踪、可打开、可复用。
- 避免同名文件覆盖导致不可追溯。
- 前端通过 Artifact 内容 URL 展示结果。
- 远程目录被清理后，本地证据仍然完整。
- 优化、经验沉淀和报告都能引用同一套产物 ID。

## Artifact 能表示什么

Artifact 可以表示：

- 单个文件。
- 多个文件。
- 一个目录。
- 一组配置文件。
- 一份下载清单。
- 一包优化证据。

重要的是它有 `artifact_id`、`locations`、`source` 和 `metadata`，而不是只靠文件路径。

## 创建时机

以下情况应创建 Artifact：

- 生成 ConfigVersion 对应配置文件。
- 下载 ERA5、WRF 输出、PALM 输出或日志。
- 生成验证报告。
- 生成图表、表格或绘图脚本。
- 生成模拟报告。
- 生成优化包。
- 需要长期保留失败诊断信息。

## 不可变原则

Artifact 一旦登记，不应覆盖其内容。如果重新生成结果，应创建新的 Artifact。

示例：

```text
旧图表：art_001
重新绘图：art_002
```

不要把 `art_001` 的文件替换成新图，然后继续声称它是同一个产物。

## 与 ConfigVersion 的关系

ConfigVersion 的配置文件通过 Artifact 保存。每个配置版本应有自己的配置 Artifact。激活某个 ConfigVersion，表示该版本关联的 Artifact 是当前正式配置。

## 与 SoftwareRun 的关系

SoftwareRun 应绑定：

- 输入 Artifact。
- 配置版本。
- 输出 Artifact。
- 日志 Artifact。

这样可以回答“这次 WRF 到底用了哪版 namelist，输入是什么，输出在哪里”。

## 与前端的关系

前端不应直接读取裸磁盘路径。正式图片、报告和分析文件应通过 Artifact 内容 URL 打开。

最终回复也不应自行拼接 `/api/media/...`，而应引用工具返回的 `content_urls`。

## 远程目录规则

远程目录是运行现场，不是长期档案。成功收集后可以清理远程中间文件。判断结果是否存在时应看本地 Artifact，而不是远程目录。

## 后续演化

后续可强化：

- 内容指纹校验。
- Artifact manifest 展示。
- 前端 Artifact 浏览器。
- Artifact 缺失时阻止 WorkflowStep 完成。
