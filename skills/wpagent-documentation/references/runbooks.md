# Runbook 写作

## 目标读者

Runbook 面向正在运行实验或排错的人。它应像现场操作手册，而不是概念介绍。

## 必须覆盖

- 目标。
- 输入。
- 前置检查。
- 标准步骤。
- 每一步成功标志。
- 失败分支。
- 日志关键词。
- 产物位置。
- 是否需要进入 `recovery-management`。
- 是否需要经验沉淀。

## 推荐主题

- WRF runbook。
- WRF FDDA runbook。
- WRF 输出收集 runbook。
- WRF 输出验证 runbook。
- WRF4PALM 和 PALMPY runbook。
- PALM smoke test runbook。
- PALM 正式运行 runbook。
- 下载和 Artifact runbook。
- 优化迭代 runbook。
- 常见失败 runbook。

## 推荐结构

```markdown
# 标题

## 目标

## 输入

## 前置检查

## 标准流程

## 成功标志

## 失败处理

## 日志关键词

## 产物

## 经验沉淀
```

## 失败处理写法

失败处理要具体：

- 看到什么日志。
- 说明什么问题。
- 先检查哪个 Artifact 或生命周期记录。
- 应加载哪个 Skill。
- 不要做什么危险操作。

不要只写“检查配置”或“重新运行”。
