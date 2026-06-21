# WPAgent 开发环境搭建

> 目标：从零开始，15 分钟内让 `python main.py` 跑出欢迎界面。

> ![搭建流程](../assets/image/setup-01-flow_zh.png)
> *图：开发环境搭建步骤*

---

## 前置要求

| 依赖 | 最低版本 | 说明 |
|------|----------|------|
| Python | 3.10+ | 推荐 3.12 |
| Git | — | 版本管理 |
| SSH 客户端 | — | 连接远程 WRF 服务器时必需 |

如需前端开发，额外需要：

| 依赖 | 版本 | 说明 |
|------|------|------|
| Node.js | 18+ | Vite + React |
| Rust | 最新 stable | Tauri 构建（仅打包需要） |

---

## 第一步：获取代码

```bash
# 项目已本地 git 初始化
cd <项目根目录>/code/V4

# 查看当前状态
git status           # 应显示 clean working tree
git log --oneline    # 应看到 initial commit
```

当前目录结构（仅核心部分）：

```
V4/
├── agent/           AI 大脑
├── app/             工具函数
├── knowledge/       知识库
├── config/          配置
├── frontend/        桌面客户端（选看）
├── main.py          入口
└── requirements.txt 依赖
```

> 详细目录结构见 [01-architecture.md](01-architecture.md#)。

---

## 第二步：Python 环境

使用 venv 创建隔离环境：

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# Linux / macOS
python3 -m venv venv
source venv/bin/activate
```

验证：
```bash
python --version   # 应 ≥ 3.10
pip --version      # 应在 venv 内
```

---

## 第三步：安装依赖

```bash
pip install -r requirements.txt

# 如需使用浏览器页面读取功能（JavaScript 渲染页面）
playwright install chromium
```

核心依赖：

| 包 | 用途 |
|---|---|
| `agno` | AI Agent 框架，提供 tool calling 循环 |
| `anthropic` | Claude API 客户端 |
| `openai` | OpenAI / 兼容 API 客户端 |
| `pyyaml` | YAML 配置解析 |
| `netCDF4` | wrfout NetCDF 文件读取 |
| `numpy` | 数值计算 |
| `matplotlib` | 图表生成 |
| `requests` | HTTP 客户端 |
| `beautifulsoup4` | HTML 解析（知识摄取 + 页面抓取） |
| `playwright` | 浏览器渲染页面读取（JS SPA 页面抓取） |

> Playwright 需要额外安装浏览器：`playwright install chromium`（约 300MB）。

验证：
```bash
pip list | findstr agno      # Windows
pip list | grep agno         # Linux/Mac

# 确认关键包可导入
python -c "import agno; print('agno OK')"
python -c "import netCDF4; print('netCDF4 OK')"
```

---

## 第四步：配置 SSH（使用远程 WRF 服务器时必需）

如果不需要远程执行（仅阅读代码或测试工具函数），可跳过此步。

### 4.1 配置 SSH 别名

编辑 `~/.ssh/config`：

```
Host wrf-server
    HostName 10.130.2.13
    User zuofengtao
    Port 22
    ServerAliveInterval 60
```

### 4.2 测试连接

```bash
ssh wrf-server
```

预期结果：成功登录到远程服务器。

> **注意**：SSH 别名必须与 `config/user_config.yaml` 中 `server.ssh_alias` 字段一致。系统启动时会自动建立 SSH 连接。

---

## 第五步：配置 AI API Key

编辑 `config/user_config.yaml`（从模板复制）：

```bash
cp config/user_config.yaml.example config/user_config.yaml
```

填入实际值：

```yaml
ai:
  provider: openai              # openai / anthropic
  model: deepseek-v4-flash
  api_key: "sk-你的真实API Key"
  base_url: https://api.deepseek.com/v1
```

**或者**使用环境变量（推荐，避免 API Key 出现在 git 工作区）：

```bash
# Windows (CMD)
set ANTHROPIC_API_KEY=sk-...

# Windows (PowerShell)
$env:ANTHROPIC_API_KEY="sk-..."

# Linux / Mac
export ANTHROPIC_API_KEY=sk-...
```

支持的环境变量：

| 环境变量 | 对应配置 | 优先级 |
|----------|---------|--------|
| `ANTHROPIC_API_KEY` | `ai.api_key`（provider=anthropic） | 环境变量 > 配置文件 |
| `OPENAI_API_KEY` | `ai.api_key`（provider=openai） | 环境变量 > 配置文件 |

> `config/user_config.yaml` 已在 `.gitignore` 中，不会提交到 git。

### 支持的 AI 服务商

| provider | 对应实现类 | 典型 model |
|----------|-----------|-----------|
| `anthropic` | `AnthropicProvider` | `claude-sonnet-4-6`, `claude-opus-4-7` |
| `openai` | `OpenAIProvider` | `gpt-4o`, `deepseek-v4-flash`（通过 `base_url` 指向任意兼容 API） |

国内用户可通过设置 `base_url` 使用兼容 OpenAI API 的国内服务商。

---

## 第六步：验证安装

运行入口脚本：

```bash
python main.py
```

预期结果：

```
╔══════════════════════════════════════════╗
║      WPAgent — WRF/PALM 模拟智能体     ║
║      AI 核心: openai (deepseek-v4-flash)  ║
╚══════════════════════════════════════════╝

> _
```

如果配置了 SSH，启动时会自动尝试连接：

```
[INFO] SSH 连接已建立 (wrf-server)
```

如果在 `>` 提示符下测试输入：

```
> 你好
```

Agent 应能正常响应问答。

---

## 桌面客户端（可选）

仅在需要前端开发时搭建：

```bash
cd frontend
npm install          # 安装前端依赖
npm run dev          # 启动 Vite 开发服务器（默认 :5173）
```

完整启动（前后端同时）：

```bash
# 在项目根目录执行（Windows）
restart-services.bat
```

---

## 常见问题

### pip install 出错

- 确保 venv 已激活
- Windows 下若编译 netCDF4 失败，从 https://www.lfd.uci.edu/~gohlke/pythonlibs/ 下载预编译 whl

### SSH 连接失败

- 确认 `~/.ssh/config` 中 `wrf-server` 配置正确
- 确认远程服务器可达：`ping 10.130.2.13`
- 如果只需本地开发，暂时无需配置 SSH

### AI API 调用失败

- 确认 API Key 正确
- 确认 `base_url` 正确（国内服务商需要具体的中转地址）
- 检查网络能否访问对应的 API 端点

### 配置文件读取失败

```bash
# 检查配置文件是否存在
ls config/user_config.yaml

# 确保格式正确
python -c "import yaml; yaml.safe_load(open('config/user_config.yaml'))"
```
