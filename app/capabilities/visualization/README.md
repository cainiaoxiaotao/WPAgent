# visualization Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装绘图与可视化相关能力：

- 绘图提示词库管理与检索
- 推荐/交互式/全部列出三种模式
- 变量→图类型匹配
- Python 代码执行环境（execute_python 的底层能力）

注：实际的绘图执行由 `execute_python` 工具调用用户传入的 Python 代码完成，
本模块管理的是"画什么图"和"提示词生成"。

## 预计依赖

- `agent/tools/plot_prompts.py` — 绘图提示词常量

## 预计对应 @tool

- `generate_plots`
- `execute_python`（部分）
