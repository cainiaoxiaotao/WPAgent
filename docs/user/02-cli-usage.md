# CLI 使用指南

## 概述

WPAgent 通过命令行界面与用户交互，支持交互模式和单次运行模式。

---

## 启动方式

```bash
# 交互模式（默认）
python main.py

# 单次运行
python main.py -i "成都区域 4层嵌套 WRF 模拟"

# 恢复上次中断的任务
python main.py --resume

# 服务器模式（为桌面客户端提供 API）
python main.py --server --port 8000
```

---

## 交互模式

交互模式是主要使用方式。启动后进入 `>` 提示符，输入自然语言描述需求即可。

### 输入类型

| 输入类型 | 示例 | Agent 行为 |
|---------|------|-----------|
| **提问** | "什么是 CFL 条件？" | 直接回答，不调工具 |
| **下达任务** | "做个成都 4 层嵌套 WRF" | 创建计划，执行工具 |
| **澄清修正** | "中心改成 30.2°N" | 调整参数，继续执行 |
| **中断** | "停一下" | 停止当前操作 |

### 输出解读

每次任务执行时，Agent 的输出包含：

1. **步骤日志** — 每一步的进展（如 `**第1步：check_remote_env** ✓`）
2. **工具调用** — AI 调用了哪些工具、输入输出
3. **最终回复** — 任务完成后 AI 的总结

### 快捷键

| 操作 | 说明 |
|------|------|
| 输入文本后回车 | 发送消息 |
| Ctrl+C | 中断当前操作 |
| Ctrl+D | 退出程序 |

---

## 单次运行模式

```bash
python main.py -i "成都区域 4层嵌套 WRF 模拟 3小时"
```

适用于脚本调用或快速测试。执行完毕后自动退出。

## 恢复模式

```bash
python main.py --resume
```

从上次中断的位置恢复。系统自动加载之前的对话历史和 plan 状态。

## 服务器模式

```bash
python main.py --server --port 8000
```

启动 HTTP API 服务器，供桌面客户端连接。API 端点：

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/chat` | POST | 发送消息，SSE 流式回复 |
| `/api/cancel` | POST | 取消当前对话 |
| `/api/config` | GET/PUT | 读取/更新配置 |
| `/api/health` | GET | 健康检查 |
| `/api/sessions` | GET/POST | 会话管理 |

---

## 环境变量

| 变量 | 用途 |
|------|------|
| `ANTHROPIC_API_KEY` | Anthropic API Key |
| `OPENAI_API_KEY` | OpenAI / 兼容 API Key |
