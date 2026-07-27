# WPAgent 运行手册

运行手册用于回答一个非常具体的问题：遇到某类任务时，应该怎样让 WPAgent 稳定地走完流程。

它和使用指南、设计文档的区别是：

| 文档类型 | 主要读者 | 主要用途 |
| --- | --- | --- |
| 使用指南 | 普通用户 | 知道怎么启动、怎么输入需求、怎么看结果。 |
| 设计文档 | 开发者 | 理解 Runtime、Skill、Tool、生命周期和产物管理的设计。 |
| 运行手册 | 调试者和高级用户 | 复现一个流程、定位一个阻塞、判断是否应该继续运行。 |

![Runbook map](../assets/images/runbook-map.svg)

## 推荐阅读顺序

1. [WRF 标准运行手册](wrf-standard-run.md)
2. [WRF + 雷达 FDDA 运行手册](wrf-fdda-run.md)
3. [ERA5 与已有数据复用手册](era5-and-data-reuse.md)
4. [WRF 失败诊断手册](wrf-failure-diagnosis.md)
5. [WRF 到 PALM 运行手册](wrf-to-palm-run.md)
6. [PALM 驱动生成手册](palm-driver-generation.md)
7. [PALM smoke test 运行手册](palm-smoke-test.md)
8. [优化闭环手册](optimization-closure.md)
9. [失败恢复手册](failure-recovery.md)

## 一条总原则

运行手册不替代 Skill。运行时仍然应该让 WPAgent 通过 Skill 和 Tool 推进任务；运行手册只是帮助人判断流程是否走偏。

## 每个手册都关注什么

每个手册都尽量包含这些内容：

| 部分 | 作用 |
| --- | --- |
| 适用场景 | 说明什么时候使用这份手册。 |
| 推荐提示词 | 给用户一个可以直接输入的自然语言任务。 |
| 应加载 Skill | 判断动态 Skill 加载是否符合预期。 |
| 关键 Tool | 判断工具暴露和调用是否符合预期。 |
| 关键产物 | 判断是否真正产生了可追踪文件。 |
| 成功判据 | 判断任务是否可以进入下一阶段。 |
| 常见问题 | 说明常见跑偏原因和恢复方向。 |
