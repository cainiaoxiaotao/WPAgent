# 配置参考

---

## 配置文件位置

| 文件 | 路径 | 说明 |
|------|------|------|
| 用户配置 | `config/user_config.yaml` | 主要配置，含 API Key |
| 配置模板 | `config/user_config.yaml.example` | 示例值模板 |
| 系统提示词 | `config/system_prompt.md` | AI 角色与行为定义 |
| 场景配置 | `config/scenarios/*.json` | 预定义模拟场景 |

---

## user_config.yaml 完整参考

```yaml
ai:
  provider: openai              # AI 服务商: openai / anthropic
  model: deepseek-v4-flash      # 模型名称
  api_key: ""                   # API Key（留空读环境变量）
  base_url: https://api.deepseek.com/v1  # API 端点地址
  temperature: 0.7              # 生成温度 (0-2)
  max_tokens: 16384             # 最大输出 token 数

server:
  ssh_alias: wrf-server         # SSH config 别名
  username: ""                  # SSH 用户名
  host: ""                      # 服务器地址
  port: 22                      # SSH 端口

wrf:
  home: /home/user/Build_WRF    # WRF 安装根目录
  wps_dir: WPS                  # WPS 目录
  wrf_exe_dir: WRF/main         # WRF 可执行文件目录
  wrf_run_dir: WRF/test/em_real # WRF 运行目录

palm:
  home: /home/user/palm         # PALM 安装目录
  palmpy_dir: /home/user/Build_WRF/palmpy-1.1.0    # PALMPY 目录
  wrf4palm_dir: /home/user/Build_WRF/WRF4PALM-*     # WRF4PALM 目录

local:
  state_dir: data/state         # 运行时状态目录
  data_dir: data                # 数据根目录
  log_dir: data/logs            # 日志目录

data:
  type: ERA5                    # 数据源类型
  local_path: data/downloads/era5       # 本地数据缓存
  remote_path: /home/user/data/ERA5     # 远程数据路径
  palmpy_input_dir_remote: /home/user/data/PALM_INPUT  # PALMPY 远程输入
  palmpy_input_dir_local: data/palm_prep/inputs         # PALMPY 本地输入
```

---

## 配置项详解

### AI 配置

| 字段 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `provider` | 是 | `openai` | 服务商类型，影响使用的 API 客户端 |
| `model` | 是 | `deepseek-v4-flash` | 模型名，传递给 API 的 model 参数 |
| `api_key` | 否 | `""` | API Key，留空则读取环境变量 |
| `base_url` | 否 | `""` | API 端点地址，兼容 OpenAI API 的服务商通过此配置 |
| `temperature` | 否 | `0.7` | 生成随机性，越低越确定，越高越有创造力 |
| `max_tokens` | 否 | `16384` | 单次响应的最大 token 数 |

### 服务器配置

| 字段 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `ssh_alias` | 是 | `wrf-server` | `~/.ssh/config` 中的 Host 别名 |
| `username` | 否 | `""` | SSH 登录用户名 |
| `host` | 否 | `""` | 服务器主机名或 IP |
| `port` | 否 | `22` | SSH 端口 |

### WRF 路径

远程路径相对于 `wrf.home` 拼接。如 `wrf.home=/home/user/Build_WRF` + `wrf.wps_dir=WPS` → `/home/user/Build_WRF/WPS`。如果路径以 `/` 开头则为绝对路径。

---

## 环境变量

| 环境变量 | 对应配置 | 优先级 |
|---------|---------|-------|
| `ANTHROPIC_API_KEY` | `ai.api_key`（provider=anthropic） | 环境变量 > 配置文件 |
| `OPENAI_API_KEY` | `ai.api_key`（provider=openai） | 环境变量 > 配置文件 |

---

## 场景配置格式

```json
{
  "region": "成都",
  "center_lat": 30.5,
  "center_lon": 104.0,
  "domains": 4,
  "dx": [10000, 3000, 1000, 1000],
  "physics": {
    "mp_physics": 8,
    "bl_pbl_physics": 1,
    "sf_surface_physics": 2
  }
}
```
