# 配置体系

## 概述

WPAgent 的配置体系分为三层：用户配置、AI 系统提示词、场景配置。配置来源支持 YAML 文件和环境变量，优先级为：环境变量 > 配置文件 > 默认值。

---

## 配置文件结构

```
config/
├── user_config.yaml            用户配置（含 API Key，已 gitignore）
├── user_config.yaml.example    配置模板（示例值）
├── system_prompt.md            AI 系统提示词
├── namelist.input              namelist 模板
├── namelist.wps                WPS namelist 模板
└── scenarios/
    └── chengdu_4nest.json        场景配置示例
```

---

## user_config.yaml

主体配置文件，包含 AI 服务商、远程服务器、WRF/PALM 路径、数据路径等。

### AI 配置

```yaml
ai:
  provider: openai              # openai / anthropic
  model: deepseek-v4-flash      # 模型名
  api_key: ""                   # API Key（留空读环境变量）
  base_url: https://api.deepseek.com/v1  # 兼容 OpenAI API 的地址
  temperature: 0.7              # 生成温度
  max_tokens: 16384             # 最大输出 token
```

| 字段 | 说明 | 环境变量 |
|------|------|---------|
| `provider` | AI 服务商类型 | — |
| `model` | 模型名称 | — |
| `api_key` | API Key（留空则读环境变量） | `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` |
| `base_url` | API 端点地址，支持国内兼容服务商 | — |
| `temperature` | 生成随机性，范围 0-2 | — |
| `max_tokens` | 单次响应最大 token 数 | — |

支持的 provider-model 组合：

| provider | 典型 model | 说明 |
|----------|-----------|------|
| `openai` | `deepseek-v4-flash`, `gpt-4o` | 通过 base_url 指向任意兼容 OpenAI API 的服务商 |
| `anthropic` | `claude-sonnet-4-6`, `claude-opus-4-7` | 使用 Anthropic API |

### 服务器配置

```yaml
server:
  ssh_alias: wrf-server      # SSH config 别名
  username: ""                # SSH 用户名
  host: ""                    # 服务器 IP
  port: 22                    # SSH 端口
```

`ssh_alias` 对应 `~/.ssh/config` 中的 Host 配置。系统启动时自动通过此别名建立 SSH 连接。

### WRF 路径配置

```yaml
wrf:
  home: /home/user/Build_WRF             # WRF 根目录
  wps_dir: WPS                           # WPS 子目录
  wrf_exe_dir: WRF/main                  # WRF 可执行文件目录
  wrf_run_dir: WRF/test/em_real           # WRF 运行目录
```

路径相对于 `wrf.home` 拼接。如果值为绝对路径（以 `/` 开头），则直接使用。

### PALM 路径配置

```yaml
palm:
  home: /home/user/palm                  # PALM 根目录
  palmpy_dir: /home/user/Build_WRF/palmpy-1.1.0  # PALMPY 目录
  wrf4palm_dir: /home/user/Build_WRF/WRF4PALM-*  # WRF4PALM 目录
```

### 本地路径配置

```yaml
local:
  state_dir: data/state      # 运行时状态
  data_dir: data             # 数据根目录
  log_dir: data/logs         # 日志目录
```

### 数据源配置

```yaml
data:
  type: ERA5                          # 数据源类型
  local_path: data/downloads/era5     # 本地缓存路径
  remote_path: /home/user/data/ERA5   # 远程数据路径
  palmpy_input_dir_remote: /home/user/data/PALM_INPUT  # PALMPY 远程输入目录
  palmpy_input_dir_local: data/palm_prep/inputs         # PALMPY 本地输入目录
```

---

## system_prompt.md

AI 的系统提示词，定义角色定位、思维框架、行为规则。

主要包含：

- **角色定位** — "你是 WRF/PALM 气象模拟智能体，有 10 年边界层气象与城市气象研究经验"
- **思维框架** — 意图判断 → 信息收集 → 方案制定 → 执行与验证
- **关键规则** — 必须先 `decompose_task` 再执行工具
- **工作流程** — WRF 和 PALM 各自的标准流程
- **约束** — 远程服务器只做数值模拟、需求驱动验证、知识库优先

---

## 场景配置

**文件**: `config/scenarios/chengdu_4nest.json`

预定义的模拟场景配置，包含区域、嵌套参数、物理方案等。供 AI 快速加载预设场景。

---

## 配置加载流程

```
WpaAgent.__init__()
    │
    ├── 读取 user_config.yaml
    │   └── API Key 优先从环境变量读取
    │
    ├── 读取 system_prompt.md
    │   └── 作为 system message 注入 AI Provider
    │
    ├── 初始化 SshSkillClient
    │   └── 使用 server.ssh_alias 连接
    │
    └── 初始化 LLM Provider
        └── 使用 ai.provider/model/api_key/base_url
```
