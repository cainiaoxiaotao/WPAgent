# WPAgent

WPAgent 是一个面向 WRF、PALM 与 WRF-PALM 耦合工作流的微气象仿真智能体。它通过 `Runtime + Skill + Tool + Lifecycle` 架构，把自然语言需求转化为可追踪的数值模拟流程，覆盖任务规划、数据准备、配置生成、远程执行、结果验证、可视化报告、优化迭代和经验沉淀。

> 当前项目仍处于研究原型阶段。正式科研模拟前，请人工审查 namelist、输入数据、运行日志和验证结果。

## Features

- WRF 中尺度模拟规划、配置、执行、监控和结果收集。
- PALM / PALMPY / WRF4PALM 微尺度模拟链路。
- CDWL 雷达数据与 WRF FDDA 工作流支持。
- 动态 Skill 加载和按需 Tool group 暴露。
- Project、Conversation、SimulationCase、WorkflowStep、SoftwareRun、ConfigVersion、Artifact 等生命周期记录。
- WRF/PALM 输出验证、报告生成和优化闭环。
- 前端文档、对话、日志和产物查看界面。

## Repository Layout

```text
.
├── agent/          # Runtime、API、tools、records、provider
├── app/            # common models、business functions、data sources
├── config/         # system prompt and user config template
├── docs/           # user/design/runbook/dev documentation
├── frontend/       # React + Vite frontend
├── knowledge/      # lightweight domain knowledge and experience notes
├── skills/         # WPAgent skill instructions
├── tests/          # pytest test suite
├── main.py         # CLI entrypoint
└── requirements.txt
```

## Requirements

Basic local requirements:

- Python 3.10+
- Node.js 18+
- An OpenAI-compatible LLM API key

For real WRF/PALM runs, you also need a remote Linux environment with the required models and data tools installed, for example:

- WRF / WPS
- PALM
- PALMPY
- WRF4PALM
- SSH access from the WPAgent host
- ERA5, radar, GIS, or other input data required by your case

## Quick Start

If you downloaded a release zip on Windows, use the bundled scripts:

```bash
install.bat
start_cli.bat
```

For the web UI, run these in two terminal windows:

```bash
start_server.bat
start_frontend.bat
```

See [Release Zip Quickstart](docs/user/release-zip-quickstart.md) for details.

Manual installation is also supported.

Install Python dependencies:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Create your local configuration:

```bash
copy config\user_config.yaml.example config\user_config.yaml
```

Edit `config/user_config.yaml` and fill in your LLM, SSH, model paths, and data paths.

Run the CLI:

```bash
python main.py
```

Start the backend API:

```bash
python -m agent.server --host 127.0.0.1 --port 8000
```

Start the frontend:

```bash
cd frontend
npm install
npm run dev
```

## Documentation

The documentation is organized into four sections:

- [User Guide](docs/user/README.md)
- [Design Docs](docs/design/README.md)
- [Runbooks](docs/runbooks/README.md)
- [Developer Docs](docs/dev/README.md)

## Configuration Safety

Do not commit:

- `config/user_config.yaml`
- API keys
- SSH usernames or server addresses
- real simulation data
- WRF/PALM output files
- runtime logs

Only commit sanitized templates such as `config/user_config.yaml.example`.

## Testing

Run Python tests:

```bash
pytest
```

Build the frontend:

```bash
cd frontend
npm run build
```

For remote WRF/PALM workflows, start with short smoke tests before running expensive simulations.

## Project Status

WPAgent is under active development. The current implementation focuses on research workflow automation rather than a polished end-user product. APIs, lifecycle schemas, Skill prompts, and Tool groups may still change.

## License

This project is released under the MIT License. See [LICENSE](LICENSE).
