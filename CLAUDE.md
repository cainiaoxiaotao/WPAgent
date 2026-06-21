# WPAgent — 操作指南

## 核心定位

WPAgent 是一个**AI 驱动的 WRF/PALM 模拟智能体**，不再依赖 Claude Code 做运行时决策。
AI 大脑通过 tool calling 调用工具函数，自主完成需求理解、实验执行、结果分析、错误修复。

## 目录结构

```
V4/
├── agent/                     # AI 大脑层
│   ├── brain.py               # 主循环（通用 AI agent）
│   ├── provider/              # AI 服务商适配
│   │   ├── base.py            # 抽象接口
│   │   ├── anthropic.py       # Claude
│   │   └── openai.py          # OpenAI / 兼容API
│   └── tools/                 # 工具定义
│       ├── wrf_tools.py       # WRF 相关工具
│       └── knowledge_tools.py # 知识库工具
├── app/                       # 工具函数（从 V2 搬运）
│   └── functions/             # provider_wrf, extract_metrics 等
├── knowledge/                 # 知识库（运行前构建）
│   ├── physics/               # 物理方案手册
│   ├── namelist/              # 参数参考
│   ├── troubleshooting/       # 错误诊断
│   └── experience/            # 历史经验（运行时积累）
├── config/
│   └── agent_config.yaml      # AI 服务商配置
├── data/                      # 运行时数据
├── main.py                    # 入口
└── requirements.txt           # 依赖
```

## 使用方式

### 1. 配置 AI 服务商

编辑 `config/agent_config.yaml`:

```yaml
provider: anthropic          # openai / anthropic
model: claude-sonnet-4-6
api_key: ""                  # 留空则读环境变量
base_url: ""                 # 代理/转发地址
```

支持任意兼容 OpenAI API 的服务商（国内第三方也可）。

### 2. 运行

```bash
# 交互模式
python main.py

# 单次运行
python main.py -i "成都区域 2025-01-08 00:00 3小时 WRF模拟 4层嵌套"

# 恢复中断
python main.py --resume
```

## 路径原则

**所有路径必须使用相对路径。** 禁止硬编码任何绝对路径（如 `D:\...`、`/home/...`）。
项目内路径统一通过 `Path(__file__).resolve().parent` 向上推导得到项目根目录，再拼接子目录。
这样做保证了代码可以随意移动目录而无需修改路径。

```python
# 正确：从当前文件推导
ROOT = Path(__file__).resolve().parent.parent  # 项目根
cfg_path = ROOT / "config" / "user_config.yaml"

# 错误：硬编码绝对路径
# cfg_path = r"D:\workspace_2026\...\config\user_config.yaml"
```

外部资源路径（如 WRF 文档源目录）应通过环境变量配置，而非硬编码。

## 关键规则

### 远程服务器只做数值模拟
远程服务器只运行 WPS 和 WRF。数据提取、验证、图表全部本地完成。
每个 trial 的 wrfout、namelist、rsl 日志必须下载到本地归档。

### 需求驱动验证
AI 大脑必须将用户需求翻译成需求契约，每次验证对照契约检查。
用户要求的每个域都必须产出且可读，缺失任何一个就是失败。

### 知识库优先
做决策前先查知识库，不要凭训练数据猜测。
每次解决新问题后自动写入经验。

### SSH 操作
所有 SSH 操作必须通过 `ssh_skill_client.py` 进行，使用 `wrf-server` 别名。
禁止手写 raw SSH 命令。

## 文档同步规则

代码变更后自动或手动运行 `python scripts/check_doc_sync.py` 检查是否需要更新文档。

| 代码变更范围 | 对应文档 | 原因 |
|---|---|---|
| `agent/tools/` | `docs/dev/03-agent-core.md` | 工具层注册/定义变化 |
| `agent/provider/` | `docs/dev/03-agent-core.md` | Provider 适配层变化 |
| `agent/runtime.py` / `agent/brain.py` | `docs/dev/03-agent-core.md` | 大脑主循环变化 |
| `app/functions/` | `docs/dev/04-app-layer.md` | 功能函数增减 |
| `config/user_config.yaml` | `docs/dev/07-configuration.md` | 配置项变化 |
| `frontend/src/` | `docs/dev/06-frontend.md` | UI 组件变化 |
| `knowledge/` 结构变化 | `docs/dev/05-knowledge-base.md` | 知识库结构变化 |
| `requirements.txt` / 启动方式 | `docs/dev/02-setup.md` | 环境依赖变化 |

提交前用 `git diff --name-only HEAD~1...HEAD` 检查变更范围，对照上表同步文档。
