# PALM smoke test 运行手册

本文描述如何用较小成本验证 PALM 流程是否能跑通。

## 适用场景

在正式长时间 PALM 模拟前，应先运行 smoke test。它的目标不是产生科学结论，而是验证配置、驱动、路径和运行环境是否正确。

## 推荐提示词

```text
基于当前已生成的 PALM 配置和驱动文件，先做一个 5 分钟 PALM smoke test，输出间隔 60 秒。请不要扩大模拟范围，不要重新运行 WRF，只验证 PALM 能否启动、运行并产生可读输出。
```

## 推荐设置

| 设置 | 建议 |
| --- | --- |
| 模拟时长 | 5 分钟。 |
| 输出间隔 | 60 秒。 |
| 区域 | 使用当前已验证的小区域。 |
| 网格 | 使用已有 PALM 配置，不临时扩大。 |
| 目标 | 验证能运行、能输出、能收集。 |

## 应加载 Skill

| 阶段 | Skill |
| --- | --- |
| 配置确认 | `palm-namelist-generation`、`palm-namelist-validation` |
| 运行 | `palm-execution`、`palm-job-monitoring` |
| 收集 | `palm-output-collection` |
| 验证 | `palm-output-validation` |
| 失败处理 | `recovery-management` |

## 成功判据

| 判据 | 说明 |
| --- | --- |
| PALM 正常启动 | 日志中没有立即退出或缺文件错误。 |
| 输出文件存在 | 至少有一个可读输出。 |
| 输出时间符合设置 | 5 分钟测试中应能看到 60 秒间隔或对应输出配置。 |
| 产物已登记 | 输出、配置和日志都应关联到当前 SimulationCase。 |

## 常见问题

| 问题 | 处理方向 |
| --- | --- |
| `.palm.config.default` 不清楚 | 它通常是 PALM 运行环境或默认配置的一部分，应在环境检查中说明来源。 |
| 静态驱动缺失 | 回到 WRF→PALM 流程，检查 GIS 和 PALMPY。 |
| 动态驱动缺失 | 检查 WRF 输出和 WRF4PALM/PALMPY 结果。 |
| 输出没有下载 | 回到 `palm-output-collection`，先列远程目录，再下载。 |
