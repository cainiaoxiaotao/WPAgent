# WPAgent 开发文档

开发文档面向维护 WPAgent 的开发者，重点说明代码边界、修改入口和验证方式。

如果你只是使用 WPAgent，请先看 [使用指南](../user/README.md)。如果你要理解设计模型，请先看 [设计文档](../design/README.md)。

![Developer architecture](../assets/images/developer-architecture.svg)

## 推荐阅读顺序

1. [架构总览](architecture.md)
2. [入口与 API](entrypoints-and-api.md)
3. [Runtime 主链路](runtime-mainline.md)
4. [Skill 与 Tool 开发](skill-and-tool-development.md)
5. [生命周期开发](lifecycle-development.md)
6. [日志与调试](logging-and-debugging.md)
7. [配置开发](configuration-development.md)
8. [测试与验证](testing.md)
9. [发布流程](release-process.md)
10. [提交边界规划](commit-boundaries.md)

## 开发原则

| 原则 | 说明 |
| --- | --- |
| API 只负责协议 | API route 接收请求、返回响应、抛 HTTP 错误，不承载复杂业务逻辑。 |
| Service 负责编排 | Service 组装 AgentRun、设置回调、处理保存消息等流程。 |
| Runtime 负责循环 | Runtime 控制 LLM 调用、工具执行、上下文压缩、生命周期上下文。 |
| Skill 负责策略 | 能通过提示词和参考文件表达的流程，不优先固化成 Python 分支。 |
| Tool 负责动作 | Tool 执行确定性动作，如读文件、SSH、下载、验证、保存配置。 |
| Lifecycle 负责状态 | 生命周期字段必须有实际使用价值，不能只作为摆设。 |

## 当前核心路径

| 模块 | 路径 |
| --- | --- |
| CLI 入口 | [main.py](../../main.py) |
| Runtime | [agent/runtime.py](../../agent/runtime.py) |
| Runtime 拆分模块 | [agent/runtime_core/](../../agent/runtime_core/) |
| API 路由 | [agent/api/](../../agent/api/) |
| Service 层 | [agent/services/](../../agent/services/) |
| 运行记录 | [agent/records/](../../agent/records/) |
| 数据模型 | [app/common/](../../app/common/) |
| Skill | [skills/](../../skills/) |
| Tool | [agent/tools/](../../agent/tools/) |
