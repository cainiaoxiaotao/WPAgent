# 配置说明

WPAgent 的用户配置文件位于：

```text
config/user_config.yaml
```

该文件决定 LLM、远程服务器、WRF、PALM、数据目录和 Web 搜索是否可用。正式运行前，应先确认配置与当前机器和远程环境一致。

## 配置文件原则

- 不要把真实 API Key、token、密码写入文档或公开截图。
- 用户给相对路径时，默认相对于 `code/V4`。
- 本地输入数据建议统一放在 `data/sources/`。
- 远程服务器只是运行 WRF／PALM 等软件的平台；长期产物应下载并登记到本地 Artifact。
- 不要让 WPAgent 使用不存在的配置路径；正式配置始终是 `config/user_config.yaml`。

## `ai`

`ai` 配置 LLM 服务。

| 字段 | 含义 | 必填 |
|---|---|---|
| `provider` | LLM provider 名称。 | 是 |
| `model` | 使用的模型名。 | 是 |
| `api_key` | API Key。 | 是 |
| `base_url` | API 地址。 | 是 |
| `temperature` | 输出随机性。数值越高越发散。 | 否 |
| `max_tokens` | 单次输出 token 上限。 | 否 |
| `context_window` | 模型上下文窗口。 | 否 |
| `compact_trigger_ratio` | 上下文压缩触发比例。 | 否 |
| `compact_target_ratio` | 压缩后目标比例。 | 否 |

建议：

- `provider` 写当前使用的服务类型，例如 `openai` 或兼容 OpenAI API 的服务。
- `model` 必须写服务商真实支持的模型名。
- `api_key` 可以写在 `user_config.yaml` 中，也可以使用环境变量 `OPENAI_API_KEY` 或 `ANTHROPIC_API_KEY`。
- `base_url` 是 API 根地址。使用第三方中转或本地代理时尤其要检查。
- `context_window` 应与模型真实上下文能力一致，写得过小会频繁压缩上下文，写得过大可能导致 API 报错。
- `compact_trigger_ratio` 表示达到上下文窗口多少比例时触发压缩。
- `compact_target_ratio` 表示压缩后保留到上下文窗口多少比例。

排查建议：

- 如果出现 `Insufficient Balance`，检查服务商余额。
- 如果出现 `Connection error`，检查网络、代理和 `base_url`。
- 如果频繁压缩上下文，检查 `context_window` 是否与模型实际能力匹配。

## `server`

`server` 是默认 SSH 连接配置。

| 字段 | 含义 |
|---|---|
| `username` | 远程用户名。 |
| `host` | 远程服务器地址。 |
| `port` | SSH 端口。 |
| `auth_type` | 认证方式，只能是 `password` 或 `key`。 |
| `password` | 密码认证使用的 SSH 密码。 |
| `identity_file` | 私钥认证使用的本地私钥路径。 |

所有远程操作应优先使用这里的配置。用户不需要在提示词里额外写 SSH 用户名和地址，除非临时切换环境。

密码认证示例：

```yaml
server:
  host: 10.0.0.1
  port: 22
  username: your_user
  auth_type: password
  password: "你的 SSH 密码"
  identity_file: ""
```

私钥认证示例：

```yaml
server:
  host: 10.0.0.1
  port: 22
  username: your_user
  auth_type: key
  password: ""
  identity_file: C:/Users/your_name/.ssh/id_ed25519
```

WPAgent 只读取这一处服务器配置，不再读取 `~/.ssh/config`。`user_config.yaml` 已被 Git 忽略，但仍应避免公开发送或截图展示其中的密码。

## `wrf`

`wrf` 描述远程 WRF 和 WPS 环境。

| 字段 | 含义 |
|---|---|
| `home` | 远程项目根目录，WPAgent 的远程工作区应位于此范围内。 |
| `wps_dir` | WPS 目录，相对 `home` 或绝对路径。 |
| `wrf_exe_dir` | WRF 编译产物目录。 |
| `wrf_run_dir` | WRF 运行目录。 |
| `wps_geog_dir` | WPS 地理数据目录。 |

运行 WRF 前，WPAgent 应检查：

- `geogrid.exe`、`ungrib.exe`、`metgrid.exe` 是否可执行。
- `real.exe`、`wrf.exe` 是否可执行。
- `WPS_GEOG` 是否存在。
- ERA5 或其它强迫数据是否覆盖目标时段。

## `palm`

`palm` 描述 PALM、PALMPY 和 WRF4PALM 环境。

| 字段 | 含义 |
|---|---|
| `home` | PALM 远程根目录。 |
| `palmpy_dir` | PALMPY 安装目录。 |
| `wrf4palm_dir` | WRF4PALM 安装目录。 |
| `wrf4palm_entry` | WRF4PALM 入口脚本。 |
| `palmrun_path` | `palmrun` 路径。 |
| `palm_jobs_dir` | PALM JOBS 目录。 |
| `mpi_ranks` | 默认 MPI 进程数。 |
| `palm_timeout_seconds` | PALM 最大等待时间。 |

PALM 运行前应先做 smoke test，确认配置、driver、palmrun 和输出收集链路可用。

## `data`

`data` 配置本地和远程数据源。

| 字段 | 含义 |
|---|---|
| `type` | 默认气象输入类型，例如 ERA5。 |
| `local_path` | 本地 WRF 输入数据目录。 |
| `remote_path` | 远程 WRF 输入数据目录。 |
| `radar_local_path` | 本地雷达数据目录。 |
| `gis_local_path` | 本地 GIS 数据目录。 |
| `palmpy_input_dir_remote` | 远程 PALMPY 输入目录。 |
| `palmpy_input_dir_local` | 本地 PALMPY 输入目录。 |
| `sources.base_dir` | 本地数据源根目录。 |
| `sources.radar` | 雷达数据子目录。 |
| `sources.gis` | GIS 数据子目录。 |
| `sources.wrf_input` | WRF 输入数据子目录。 |

推荐结构：

```text
data/
├── sources/
│   ├── radar/
│   ├── wrf_input/
│   ├── building/
│   ├── terrain/
│   └── landuse/
└── gis/
```

常见数据放置规则：

- ERA5 或其它 WRF 输入数据放在 `data/sources/wrf_input/`。
- 雷达 CSV、Little_r `obs` 文件或站点元数据放在 `data/sources/radar/`。
- PALMPY 使用的建筑、地形、土地利用等 GIS 数据放在 `data/gis/` 或 `data/sources/building/`、`data/sources/terrain/`、`data/sources/landuse/`。
- `data/` 是运行数据目录，默认不进入 Git。发布包也不包含真实 ERA5、雷达、GIS、WRF 输出或 PALM 输出。

## ERA5 / CDS API

WPAgent 的 ERA5 自动下载使用 Copernicus Climate Data Store 的 CDS API。第一次使用前需要用户自己注册 CDS 账号，并在本机配置 `.cdsapirc`。

Windows 常见位置：

```text
C:\Users\<用户名>\.cdsapirc
```

Linux/macOS 常见位置：

```text
~/.cdsapirc
```

`.cdsapirc` 示例：

```yaml
url: https://cds.climate.copernicus.eu/api
key: <你的 CDS API Key>
```

注意：

- `.cdsapirc` 不属于 WPAgent 代码目录，也不要提交到 GitHub。
- Python 环境需要安装 `cdsapi`。
- 如果 ERA5 下载失败，先检查 CDS 账号、API Key、数据集授权、网络连接和磁盘空间。

## `web`

`web` 控制 Web 搜索能力。

| 字段 | 含义 |
|---|---|
| `enabled` | 是否启用 Web 搜索。 |
| `search_provider` | 搜索服务商。 |
| `search_api_key` | 搜索 API Key。 |
| `timeout_seconds` | 搜索超时时间。 |
| `max_results` | 返回结果数量。 |
| `allowed_domains` | 限制允许访问的域名。 |
| `blocked_domains` | 禁止访问的域名。 |

当前推荐配置：

```yaml
web:
  enabled: true
  search_provider: tavily
  search_api_key: "你的 Tavily API Key"
  timeout_seconds: 30
  max_results: 5
  allowed_domains: []
  blocked_domains: []
```

字段统一使用 `web.search_api_key`。也可以用环境变量 `TAVILY_API_KEY`。不要再在新配置中使用旧字段 `web.tavily_api_key`。

Web 搜索适合查官方 namelist 文档、参数含义和错误信息。搜索结果不能直接替代当前版本的日志、配置校验和实际运行结果。

## 最小配置检查提示词

```text
请检查当前 config/user_config.yaml 是否足以运行一次 WRF 测试。只检查配置和远程环境，不要启动模拟。
```

## 下一步

配置确认后，按任务类型阅读 [WRF 工作流](wrf-workflow.md)、[PALM 工作流](palm-workflow.md) 或 [WRF→PALM 工作流](wrf-to-palm-workflow.md)。
