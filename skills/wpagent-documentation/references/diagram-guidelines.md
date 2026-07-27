# 图示规范

## 适用场景

以下内容适合配图：

- 系统架构。
- 用户工作流。
- 生命周期状态。
- Skill 动态加载。
- Tool group 暴露。
- WRF／PALM／WRF→PALM 链路。
- Artifact 数据布局。
- 优化闭环。
- 失败恢复路由。

## 图片要求

- 图片放在 `docs/assets/images/`。
- 图片中文字使用英文。
- 文档正文使用中文。
- 优先使用 SVG，便于版本管理。
- 风格保持简洁技术文档风格：白底、深灰线条、少量蓝绿强调。
- 图不要装饰化；每个元素都要帮助理解流程或结构。

## 命名

使用短横线命名：

```text
wpagent-architecture.svg
skill-loading.svg
tool-groups.svg
lifecycle-model.svg
wrf-workflow.svg
optimization-loop.svg
```

## Markdown 引用

从 `docs/user/` 引用：

```markdown
![Diagram Title](../assets/images/file-name.svg)
```

从 `docs/design/`、`docs/dev/` 或 `docs/runbooks/` 引用时同样使用：

```markdown
![Diagram Title](../assets/images/file-name.svg)
```

## 图中文字

用英文短标签：

- `User Request`
- `Runtime Core`
- `Skill Loading`
- `Tool Groups`
- `Lifecycle Records`
- `Artifacts`
- `Recovery Routing`
- `Optimization Loop`

不要在图片里使用大段说明文字。说明放在 Markdown 正文里。
