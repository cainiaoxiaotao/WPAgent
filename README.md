<p align="center">
  <img src="frontend/public/logo.png" alt="WPAgent Logo" width="160" />
</p>

<h1 align="center">WPAgent</h1>

<p align="center">
  基于 WRF-PALM 耦合的多尺度微气象仿真智能体
</p>

<p align="center">
  <a href="https://github.com/cainiaoxiaotao/WPAgent/releases/tag/v4.0.1">下载发布包</a>
  ·
  <a href="docs/user/README.md">用户文档</a>
  ·
  <a href="docs/design/README.md">设计文档</a>
  ·
  <a href="docs/runbooks/README.md">运行手册</a>
</p>

> WPAgent 目前仍是研究原型。正式科研模拟前，请人工审查输入数据、namelist、远程运行日志、验证结果和最终报告。

## 项目简介

WPAgent 面向城市气象、边界层过程与微尺度环境研究，构建了覆盖 WRF 中尺度模拟、PALM 大涡模拟及 WRF→PALM 动态耦合的智能化工作流。系统通过任务规划、数据准备、配置生成、远程执行、结果验证、可视化分析、优化迭代与经验沉淀等模块，把自然语言需求转化为可追踪、可复用的数值模拟过程。

它不是简单的脚本集合，而是一个以 `Runtime + Skill + Tool + Lifecycle` 为核心的智能体系统：

- `Runtime` 负责调度 LLM、上下文、生命周期和工具调用。
- `Skill` 保存分阶段工作流提示词和领域知识。
- `Tool` 执行文件、远程、下载、配置、运行、验证和报告等确定性操作。
- `Lifecycle` 记录 Project、Conversation、SimulationCase、WorkflowStep、SoftwareRun、ConfigVersion、Artifact 和 AgentRun。

## 能力概览

- WRF 中尺度模拟：规划、ERA5 数据准备、嵌套网格、namelist 生成、WPS/WRF 执行、输出收集。
- WRF FDDA：支持 CDWL 激光雷达观测处理、观测文件生成和 obs nudging 工作流。
- PALM 微尺度模拟：static driver、dynamic driver、PALM 配置、smoke test、输出验证和收集。
- WRF→PALM 耦合：WRF 输出向 PALM 驱动文件转换，并推进 PALM 运行。
- 结果验证：L1 完整性、L2 物理合理性、L3 外部数据交叉验证、L4 用户自定义验证。
- 优化迭代：基于物理假设、验证证据和用户目标提出候选方案（candidate），并比较基准方案（baseline）与候选方案。
- 经验沉淀：把成功配置、失败修复、无效尝试和场景经验写入知识库。
- 前端界面：查看对话、日志、生命周期、文档和产物。

## 工作流示意

![WPAgent User Workflow](docs/assets/images/user-workflow.svg)

## 模拟链路

![Simulation Chains](docs/assets/images/simulation-chains.svg)

## 系统架构

![Developer Architecture](docs/assets/images/developer-architecture.svg)

## 目录结构

```text
.
├── agent/          # Runtime、API、services、tools、records、provider
├── app/            # 生命周期模型、业务函数、数据源处理、SSH 服务
├── config/         # 系统提示词和用户配置模板
├── docs/           # 用户文档、设计文档、运行手册、开发文档
├── frontend/       # React + Vite 前端
├── knowledge/      # 轻量知识库和经验沉淀
├── skills/         # WPAgent 分阶段 Skill 提示词
├── tests/          # pytest 测试
├── main.py         # 命令行入口
└── requirements.txt
```

## 环境要求

本地基础环境：

- Python 3.10 或更高版本。
- Node.js 18 或更高版本。
- 一个兼容 OpenAI API 的 LLM 服务与 API Key。
- 如果需要 Web 搜索，需要 Tavily API Key，统一填写到 `web.search_api_key`。
- 如果需要自动下载 ERA5，需要 Copernicus Climate Data Store（CDS）账号，并在本机配置 `.cdsapirc`。

真实 WRF/PALM 运行还需要远程 Linux 环境，例如：

- 已编译的 WRF / WPS。
- 已安装的 PALM、PALMPY、WRF4PALM。
- 本机可以通过 SSH 访问远程服务器。
- 任务需要的 ERA5、雷达、GIS、建筑物、地形等输入数据。

## 必填配置概览

首次运行前，复制 `config/user_config.yaml.example` 为 `config/user_config.yaml`，至少检查下面几类配置：

| 配置块 | 作用 | 常见必填内容 |
|---|---|---|
| `ai` | LLM 服务。 | `provider`、`model`、`api_key`、`base_url`、`context_window`。 |
| `web` | Web 搜索。 | `enabled`、`search_provider`、`search_api_key`。 |
| `server` | 远程 SSH 入口。 | `ssh_alias`、`project_root`、`allowed_paths`。 |
| `wrf` | 远程 WRF/WPS 环境。 | `wps_dir`、`wrf_run_dir`、`wps_geog_dir`。 |
| `palm` | 远程 PALM/PALMPY/WRF4PALM 环境。 | `palmpy_dir`、`wrf4palm_dir`、`palmrun_path`、`palm_jobs_dir`。 |
| `data` | 本地和远程数据目录。 | `local_path`、`remote_path`、`radar_local_path`、`gis_local_path`。 |

ERA5 自动下载不把账号写入 `user_config.yaml`。请先到 Copernicus CDS 注册账号，并按 CDS API 页面提示在本机用户目录配置 `.cdsapirc`。Windows 通常是 `C:\Users\<用户名>\.cdsapirc`，Linux/macOS 通常是 `~/.cdsapirc`。

SSH 连接优先使用 `server.ssh_alias`，该别名必须能在普通终端中直接连接，例如：

```bash
ssh wrf-server
```

对应配置通常写在 `~/.ssh/config` 或 Windows 的 `C:\Users\<用户名>\.ssh\config` 中。

## 快速开始

### 方式一：下载发布压缩包

如果只是想试用，推荐先下载：

[WPAgent-v4.0.1.zip](https://github.com/cainiaoxiaotao/WPAgent/releases/tag/v4.0.1)

解压后运行：

```bat
install.bat
```

然后复制并编辑配置：

```bat
copy config\user_config.yaml.example config\user_config.yaml
```

填写自己的 LLM、SSH、WRF/PALM 和数据路径后，可以启动命令行：

```bat
start_cli.bat
```

如果要使用前端界面，分别启动后端和前端：

```bat
start_server.bat
start_frontend.bat
```

然后打开：

```text
http://127.0.0.1:5173
```

更详细的说明见：[发布包快速开始](docs/user/release-zip-quickstart.md)。

### 方式二：从源码安装

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy config\user_config.yaml.example config\user_config.yaml
```

编辑 `config/user_config.yaml` 后运行：

```bat
python main.py
```

启动前端界面：

```bat
python -m agent.server --host 127.0.0.1 --port 8000
cd frontend
npm install
npm run dev
```

## 配置安全

请不要提交或公开以下内容：

- `config/user_config.yaml`
- API key
- SSH 用户名、服务器地址和私钥
- ERA5、雷达、GIS 等真实数据
- WRF/PALM 输出文件
- 运行日志和调试缓存

仓库中只保留脱敏模板，例如 `config/user_config.yaml.example`。

## 测试

运行 Python 测试：

```bat
pytest
```

构建前端：

```bat
cd frontend
npm run build
```

真实 WRF/PALM 任务建议先做短时段冒烟测试（smoke test），再运行长时段或高分辨率模拟。

## 文档入口

- [用户文档](docs/user/README.md)：安装、配置、运行、查看结果和排错。
- [设计文档](docs/design/README.md)：生命周期、Runtime、Skill、Tool 和前端协议。
- [运行手册](docs/runbooks/README.md)：WRF、PALM、WRF→PALM、验证、优化和经验沉淀流程。
- [开发文档](docs/dev/README.md)：测试、发布、提交边界和贡献约定。

## 项目状态

WPAgent 仍在快速演进中。当前版本重点验证研究工作流自动化能力，而不是提供完全封装的商业软件体验。后续的 API、生命周期字段、Skill 提示词、Tool group 和前端交互仍可能调整。

## 许可证

本项目使用 MIT License。详见 [LICENSE](LICENSE)。
