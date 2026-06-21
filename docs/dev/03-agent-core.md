# WPAgent 大脑核心

## 概述

大脑层是 WPAgent 的决策中心。它基于**手动 LLM 工具调用循环**（而非 agno 的 `Agent.run()` 黑盒），自主控制每次 AI 调用、工具执行、结果回传的完整生命周期。

这种手动循环的设计动机：系统在工具调用间需要控制权来执行中断检查、Plan 校验、自动错误分析等插桩操作，这些在 agno 黑盒内部无法实现。

---

## WpaAgent 类

**文件**：`agent/runtime.py`

`WpaAgent` 是整个系统的核心类。它的职责：

1. 管理消息历史（跨 `run()` 调用持久化）
2. 维护工具注册表（agno Function 对象的索引）
3. 运行手动 tool calling 循环
4. 处理中断、模式切换、上下文压缩

### 初始化流程

```python
agent = WpaAgent(
    api_key=api_key,
    model=model,
    base_url=base_url,
    system_prompt=system_prompt,
    tools=all_tools,         # agno Function / Toolkit 列表
    memory_dir=memory_dir,
)
```

初始化的 4 个步骤：

```
Step 1: 提取 Function 对象
    └── 遍历 tools 列表，区分 Function 和 Toolkit
    └── 构建 name → Function 的字典 self._tools

Step 2: 构建 Tool Schema
    └── 对每个 Function 调用 fn.to_dict()
    └── 包装成 OpenAI 格式: {"type": "function", "function": fn_dict}

Step 3: 初始化 LLM Provider
    └── 用 ProviderConfig 创建 OpenAIProvider（当前固定）
    └── 设置 system_prompt、temperature、max_tokens

Step 4: 注册中断处理
    └── threading.Event 做中断标记
    └── 注册 SIGINT 处理器（Ctrl+C → 中断当前操作）
```

### run() 方法生命周期

```
┌─────────────────────────────────────────────────────────────────┐
│  agent.run("成都 4层嵌套 WRF 模拟")                              │
├─────────────────────────────────────────────────────────────────┤
│  1. 重置中断标记                                                  │
│  2. 追加用户消息到 self._messages                                  │
│  3. 调用 _run_loop() 进入工具调用循环                               │
│     └── 循环内：AI 调用 → 工具执行 → 结果回传 → 再调 AI → ...      │
│     └── 最多 MAX_TOOL_ROUNDS (99999) 轮                            │
│  4. 调用 _inject_context_summary() 注入上下文摘要                   │
│  5. 调用 ai_response() 显示 AI 回复                                 │
│     └── 回复前执行 _strip_dsl_markup() 清理 DSL 标签               │
│  6. 返回回复文本                                                    │
└─────────────────────────────────────────────────────────────────┘
```

> 注：`_strip_dsl_markup()` 使用正则清除 LLM 输出中的 `<DSML tool_calls>` 和 `<invoke name="...">` 标签，确保最终回复不含 DSL 标记。

> ![Agent 生命周期](../assets/image/agent-01-lifecycle_zh.png)
> *图：一次 agent.run() 的完整生命周期*

### _run_loop() 工具调用循环

这是核心循环，每次 run() 内反复执行直到 AI 给出纯文本回复。

```
Round 1..N:
  │
  ├── a) 调用 LLM provider.chat(messages, tools, temperature=0.1)
  │     温度策略：工具选择阶段用 0.1（确定性），最终回复用 0.7（自然度）
  │
  ├── b) 记录 assistant 消息到历史
  │
  ├── c) 检测 AI 回复
  │     ├── 无 tool_calls → LLM 说完了
  │     │   └── 用 0.7 重新生成一次最终回复（提升自然度）
  │     │   └── 返回 content
  │     │
  │     └── 有 tool_calls → 需要执行工具
  │         └── 对每个 tool_call 依次执行：
  │             ├── 中断检查（用户是否按了 Ctrl+C）
  │             ├── QA 模式保护（问答模式下不执行工具）
  │             ├── Plan 校验（执行类工具必须有活跃 plan）
  │             ├── 昂贵操作确认（保留接口，暂未启用）
  │             ├── 查找并执行 fn.entrypoint(**tc.input)
  │             ├── 自动错误分析（失败时附加修复建议）
  │             ├── 自动摘要（为大模型提取关键信息）
  │             ├── 追加 tool_result 到消息历史
  │             └── 自动追踪（匹配 plan step 时标记 completed）
  │
  └── d) 注入 plan 进度提示 → 继续下一轮 Round N+1

达到 MAX_TOOL_ROUNDS → 强制终止
```

### Plan 校验规则

系统要求：**执行类工具必须先有活跃的 plan**。这是防止 AI 跳过规划直接执行的安全性设计。

```
_ALWAYS_ALLOWED_TOOLS = {
    # 规划类：创建/查看/更新 plan 的工具
    "decompose_task", "get_plan_status", 
    "update_step_status", "reflect_on_completion",
    # 信息收集类：不需要 plan 就可以调用
    "query_knowledge", "search_knowledge", "list_knowledge",
    "check_remote_env", "check_data_source", 
    "ssh_execute", "read_file", "list_trials",
    # 进化查询类：只读操作，查看候选/Skill
    "list_evolution_candidates", "list_skills", "match_skills",
    "evaluate_evolution_candidate",
}

规则：
- 非 ALWAYS_ALLOWED 工具 → 检查 _PLAN_STATE 中是否有 status=in_progress
- 没有活跃 plan → 返回 rejected，提示先调用 decompose_task
```

---

## AI Provider 抽象层

**文件**：`agent/provider/`

### 核心类型

```python
@dataclass
class Message:
    role: str                    # "user" | "assistant" | "tool"
    content: str | list | None
    tool_calls: list[ToolCall] | None
    tool_call_id: str | None
    name: str | None
    reasoning_content: str       # DeepSeek thinking mode 专用

@dataclass
class ToolCall:
    id: str
    name: str
    input: dict

@dataclass
class Response:
    content: str
    tool_calls: list[ToolCall] | None
    stop_reason: str
    reasoning_content: str
```

### 抽象接口

```python
class AIProvider(ABC):
    def __init__(self, config: ProviderConfig): ...
    
    @abstractmethod
    def _init_client(self):
        """初始化 API 客户端"""
    
    @abstractmethod
    def chat(self, messages, tools, temperature=None) -> Response:
        """发送对话并获取回复"""
```

### 工厂模式

```python
def create_provider(config: ProviderConfig) -> AIProvider:
    if provider_name == "anthropic":
        return AnthropicProvider(config)
    elif provider_name == "openai":
        return OpenAIProvider(config)
    else:
        raise ValueError(f"不支持的 AI 服务商: {provider_name}")
```

注意：当前 `WpaAgent.__init__()` 中硬编码了 `OpenAIProvider`，`create_provider` 工厂函数目前未被使用。这是后续重构的候选点——将 Provider 创建交给工厂函数统一管理。

> ![Provider 类图](../assets/image/agent-03-provider_zh.png)
> *图：AI Provider 抽象层类图*

### 当前实现

| Provider | 文件 | 实现细节 |
|----------|------|----------|
| OpenAI | `agent/provider/openai.py` | 使用 `openai.OpenAI()` 客户端，支持任意兼容 OpenAI API 的服务商（通过 `base_url` 配置） |
| Anthropic | `agent/provider/anthropic.py` | 使用 `anthropic.Anthropic()` 客户端，适配 Anthropic 的 tool use 格式 |

---

## Tool 注册机制

**文件**：`agent/tools/`

### 工具定义方式

工具通过 agno 的 `@tool` 装饰器定义。每个工具是一个 Python 函数 + JSON Schema：

```python
# agent/tools/wrf_tools.py 示例
from agno.tools import tool

@tool(name="run_wrf", show_result=True)
def _handle_run_wrf(domains: int = 4, start_time: str = "", run_hours: int = 3) -> str:
    """运行 WPS + WRF 模拟。
    
    Args:
        domains: 嵌套域数量
        start_time: 起始时间 "YYYY-MM-DD HH:MM"
        run_hours: 模拟时长（小时）
    """
    # ... 调用 app/functions/provider_wrf.py ...
    return json.dumps({"status": "success", "trial_dir": "..."})
```

agno 自动从函数签名和 docstring 中提取 JSON Schema，包括参数名、类型、描述、是否必填。`@tool` 装饰器将函数包装为 `Function` 对象。

### 工具分组

工具按领域分散在 `agent/tools/` 的多个文件中：

```python
# main.py / server.py 中集中收集
from agent.tools.wrf_tools import WRF_TOOLS                 # WRF 执行/配置工具
from agent.tools.palm_tools import PALM_TOOLS                # PALM 执行工具
from agent.tools.knowledge_tools import KNOWLEDGE_TOOLS      # 知识库查询
from agent.tools.data_tools import DATA_TOOLS                # 数据下载管理
from agent.tools.debug_tools import DEBUG_TOOLS              # 调试诊断
from agent.tools.validation_tools import VALIDATION_TOOLS    # 输出验证
from agent.tools.execution_tools import EXECUTION_TOOLS      # Python 代码执行
from agent.tools.qloop_tools import QLOOP_TOOLS              # Q-Loop 质量闭环
from agent.tools.radar_tools import RADAR_TOOLS              # CDWL 激光雷达数据
from agent.tools.data_source_tools import DATA_SOURCE_TOOLS  # 数据源注册表
from agent.tools.download_tools import DOWNLOAD_TOOLS        # 后台数据下载
from agent.tools.evolution_tools import EVOLUTION_TOOLS      # 受控进化查询/评测
from agent.tools.obsgrid_tools import OBSGRID_TOOLS          # 观测 nudging 网格
from agent.tools.web_tools import WEB_TOOLS                  # 联网搜索/页面抓取
from agent.planning import PLANNING_TOOLS                    # 任务规划

all_tools = WRF_TOOLS + PALM_TOOLS + KNOWLEDGE_TOOLS + DATA_TOOLS + DEBUG_TOOLS \
          + VALIDATION_TOOLS + EXECUTION_TOOLS + QLOOP_TOOLS \
          + RADAR_TOOLS + DATA_SOURCE_TOOLS + DOWNLOAD_TOOLS + PLANNING_TOOLS \
          + EVOLUTION_TOOLS + OBSGRID_TOOLS + WEB_TOOLS
```

> ![Tool Calling](../assets/image/agent-02-tool-calling_zh.png)
> *图：Tool 定义→注册→执行的完整链路*

### 当前工具清单

| 分组 | 工具名 | 功能 |
|------|--------|------|
| Planning | `decompose_task` | 分解任务为有序步骤（支持 max_retries Q-Loop 参数） |
| Planning | `update_step_status` | 更新步骤状态 |
| Planning | `get_plan_status` | 查看计划进度 |
| Planning | `reflect_on_completion` | 任务完成后的反思总结 |
| Planning | `diagnose_failure` | 诊断失败原因（Q-Loop 闭环） |
| Planning | `get_qloop_status` | 查看 Q-Loop 质量闭环状态 |
| Planning | `diagnose_palm_log` | 诊断 PALM 运行日志 |
| WRF/PALM | `check_guard` | 护栏检查（WRF: metrics 模式 / PALM: trial 目录扫描） |
| WRF/PALM | `check_requirement` | 需求契约检查（WRF: 域+温度 / PALM: 变量+时间间隔） |
| WRF/PALM | `generate_plots` | 获取绘图建议（含提示词），AI 用 execute_python 绘制 |
| WRF/PALM | `validate_output` | 模拟输出验证（L1 数据完整性 / L2 物理合理性 / L3 交叉验证） |
| WRF/PALM | `execute_python` | 在本地执行 Python 代码（预导入 numpy/xarray/pandas/matplotlib） |
| WRF | `run_wrf` | 执行 WPS + WRF |
| WRF | `validate_namelist_config` | 验证 namelist 配置 |
| WRF | `apply_namelist_changes` | 修改 namelist 参数 |
| WRF | `generate_namelist` | 生成 namelist 文件 |
| WRF | `extract_metrics` | 提取 wrfout 指标 |
| WRF | `check_remote_env` | 检查远程环境 |
| WRF | `download_trial` | 下载远程结果 |
| PALM | `run_palmpy` | 执行 PALMPY 预处理 |
| PALM | `generate_palmpy_config` | 生成 PALMPY 配置 |
| PALM | `run_wrf4palm` | WRF4PALM 转换 |
| PALM | `run_palm` | 执行 PALM 模拟 |
| PALM | `check_palm_env` | 预检 PALM 环境 |
| PALM | `check_palm_job` | 轮询 PALM 作业状态 |
| PALM | `download_palm_trial` | 下载 PALM 远程结果 |
| PALM | `inspect_palm_output` | 检查 PALM 关键变量 |
| PALM | `generate_palm_namelist` | 生成 PALM namelist |
| PALM | `list_wrf_trials` | 列出 WRF trial 供 WRF4PALM 选择 |
| PALM | `prepare_wrf4palm_data` | 复制 wrfout 到 WRF4PALM 目录 |
| Knowledge | `query_knowledge` | 查询知识库 |
| Knowledge | `search_knowledge` | 搜索知识库 |
| Knowledge | `write_experience` | 写入运行经验 |
| Data | `check_data_source` | 检查数据源 |
| Data | `download_era5` | 下载 ERA5 数据 |
| Q-Loop | `diagnose_failure` | 三层诊断（规则 → 知识库 → LLM 推理） |
| Q-Loop | `get_qloop_status` | 查询 Q-Loop 重试状态 |
| Radar | `register_radar_source` | 注册 CDWL 激光雷达 CSV 数据源 |
| Radar | `convert_radar_to_obs` | 雷达 CSV 转换为 WRF little_r OBS_ASCII 格式 |
| DataSource | `list_sources` | 列出可用数据源（building/terrain/landuse/wrf_input） |
| DataSource | `describe_source` | 查看数据源详情 |
| DataSource | `fetch_source_data` | 从注册表获取指定数据 |
| Download | `download_wrf_input` | 后台提交 ERA5 下载（不阻塞，立即返回 job_id） |
| Download | `check_download_progress` | 查询后台下载进度 |
| Download | `list_download_jobs` | 列出所有下载任务 |
| Debug | `list_trials` | 列出历史 trial |
| Debug | `ssh_execute` | 执行 SSH 命令 |
| Debug | `edit_source_file` | 安全地在项目内编辑 .py 文件（配置开关控制） |
| Evolution | `list_evolution_candidates` | 列出进化候选 |
| Evolution | `list_skills` | 列出已发布 Skill |
| Evolution | `match_skills` | 按任务条件匹配 Skill |
| Evolution | `evaluate_evolution_candidate` | 运行候选回归评测 |
| OBSGRID | `prepare_radar_obsgrid` | 雷达观测转 WRF OBS_DOMAIN 文件 |
| Web | `web_search` | 联网搜索（Tavily/HTTP 引擎） |
| Web | `fetch_webpage` | HTTP 页面抓取与内容提取 |
| Web | `browser_read_page` | Playwright 浏览器渲染页面读取 |

---

## Planning 系统

**文件**：`agent/planning/`

Planning 系统确保 AI 在任何复杂操作前先制定计划，而不是随机调用工具。

### 核心流程

```
用户输入 → AI 调用 decompose_task → 分解为步骤 → 按顺序执行 → 完成时更新状态
                                                         │
                                                  （失败时重新规划）
```

### 计划模板

系统预定义了多个工作流模板，供 `decompose_task` 使用：

| 模板 | 场景 | 步骤数 |
|------|------|--------|
| `full` | 完整的 WRF 模拟 | 10 步 |
| `rerun` | 修正参数后重跑（含 Q-Loop 质量闭环检测） | 8 步 |
| `analyze` | 仅分析已有结果 | 5 步 |
| `check` | 仅检查远程环境 | 1 步 |
| `palmpy` | PALMPY 预处理 | 4 步 |
| `palm` | PALM 大涡模拟（已有 WRF 数据，直接跑 WRF4PALM+PALM） | 16 步 |
| `palm_rerun` | PALM 修正重跑（含 Q-Loop） | 12 步 |
| `wrf_palm` | WRF+PALM 耦合模拟（WRF → 验证门控 → WRF4PALM → PALM） | 33 步 |

模板通过关键词自动匹配（优先级从高到低）：

```python
"palmpy" / "静态数据生成"     → palmpy       # 放最前，避免误匹配 WRF
"检查环境" / "check 环境"     → check
"雷达" / "cdwl" / "lidar" / "激光雷达"
  → 设置 _RADAR_DETECTED 标记（用于 wrf_palm 模板注入雷达步骤）
"palm 重跑" / "palm 修复"    → palm_rerun
"重跑" / "rerun" / "fix"      → rerun
"诊断" / "调参" / "优化"      → 含 "palm" 则 palm_rerun，否则 rerun
"分析" / "查看结果" / "画图"   → analyze
"palm 大涡模拟" / "palm 模拟" / "大涡模拟" → wrf_palm（耦合模板）
"palmpy" / "静态数据生成"     → palmpy
"检查" / "check"              → check
其他                           → full
```

当用户输入含"雷达"/"cdwl"/"lidar"关键词时，全局标记 `_RADAR_DETECTED` 设置为 True。如果匹配到 `wrf_palm` 模板，则 `_inject_radar_steps()` 会在 `query_knowledge` 步骤之后插入 `register_radar_source` 和 `convert_radar_to_obs` 两个雷达步骤。

AI 也可以通过 `steps` 参数传入自定义步骤，覆盖内置模板。自定义步骤会经过 `validate_plan_steps()` 的三层校验：
- 步骤名称是否为已知工具
- 是否存在重复步骤
- 关键步骤（如 `run_wrf`）是否缺失

### 状态跟踪

```python
_PLAN_STATE = {
    "plan_20260609_120000_1": {
        "plan_id": "plan_20260609_120000_1",
        "description": "成都 4层嵌套 WRF 模拟",
        "plan_type": "full",
        "steps": [
            {"step": 1, "name": "check_remote_env", "status": "completed"},
            {"step": 2, "name": "query_knowledge", "status": "completed"},
            {"step": 3, "name": "generate_namelist", "status": "in_progress"},
            ...
        ],
        "total_steps": 10,
        "completed_steps": 2,
        "failed_steps": 0,
        "status": "in_progress",
    }
}
```

### 自动追踪

`auto_complete_step()` 在工具执行后自动将匹配的步骤标记为 `completed`。`build_next_step_hint()` 在每轮工具循环末尾自动注入进度提示到消息历史，让 AI 知道当前做到哪一步、下一步该做什么。

### Q-Loop 质量闭环

关键质量门（`check_guard`、`check_requirement`、`validate_output`）失败时自动触发 Q-Loop 计数：

```
质量门失败 → Q-Loop 计数 +1
    ├── 未达上限 → 引导 AI 诊断 → 调参 → 重跑
    └── 达到上限 → 标记 escalated，提示人工介入
```

Q-Loop 状态包含在 `_PLAN_STATE` 中：
- `retry_count`：当前重试次数
- `max_retries`：最大重试上限（decompose_task 时指定，默认 3）
- `history`：每次质量门失败的记录
- `escalated`：是否已超限需人工介入

`build_next_step_hint()` 在每轮末尾自动注入 Q-Loop 提示：
- `⚠️ Q-Loop 已达重试上限 (3/3)，需人工介入`
- `Q-Loop 已重试 2/3 次`

---

## 上下文管理

**文件**：`agent/context/compressor.py`，嵌入在 `runtime.py` 的 `_inject_context_summary()` 中。

### 上下文压缩策略

系统采用了"注入式压缩"而非"裁剪式压缩"：

```python
def _inject_context_summary(self):
    # 1. 收集 Plan 状态 (_PLAN_STATE)
    # 2. 收集 Tool 缓存 (_TRIAL_STATE._tool_cache)
    # 3. 读取最近 50 条消息（提取错误信息）
    # 4. 调用 compressor.build_context_summary() 生成结构化摘要
    # 5. 将摘要作为 user message 注入消息历史
```

压缩发生在每次 `run()` 完成后。下一轮 `run()` 调用时，LLM 自动读到注入的摘要，无需额外逻辑。

### 消息历史策略

不裁剪消息历史。设计假设是：正常 WRF 任务的对话量远小于 128K token 的上下文窗口。如果超出，API 会返回清晰的 context length 错误。

---

## 错误分析系统

工具调用的结果在返回 AI 之前经过两道自动化处理：

### 1. 自动错误分析 (`_analyze_and_enhance`)

```python
工具返回结果 → 检查是否为 JSON → 检查 status 是否为 error/failed
    → 调用 error_analyzer.analyze_tool_error()
    → 分析结果附加为 _error_analysis 字段
    → 返回增强后的 JSON
```

附加的分析结果包含：

```json
{
    "status": "failed",
    "error": "real.exe 崩溃",
    "_error_analysis": {
        "category": "边界条件错误",
        "severity": "high",
        "fix": "检查 namelist.input 中 e_vert 与 eta_levels 的匹配",
        "suggested_params": {"e_vert": 45},
        "needs_human": false
    }
}
```

### 2. 自动摘要 (`_add_tool_summary`)

当工具返回的 JSON 数据过大时，`tool_output_summarizer.summarize_tool_result()` 提取关键信息作为 `_llm_summary` 字段注入，帮助 AI 快速理解结果要点，同时保留原始数据的完整性。

---

## 运行模式

`WpaAgent` 支持两种运行模式，通过 `set_mode()` 切换：

### normal 模式（默认）

完整的工具调用能力。AI 可以调用所有注册的工具，执行 WRF/PALM 模拟等操作。

### qa 模式（问答模式）

仅回答用户问题，不调用任何工具（除了 `get_plan_status`）。适用于用户只需要知识问答而非执行任务的场景。

切换逻辑嵌入在 `main.py` 的 `_interactive_loop()` 中：

```python
if _is_question(user_input):
    agent.set_mode("qa")    # 提问 → 问答模式
content = agent.run(user_input)
agent.set_mode("normal")    # 恢复普通模式
```

---

## 中断处理

### Ctrl+C 中断

```python
def _setup_interrupt_handlers(self):
    def _on_sigint(signum, frame):
        self._interrupted.set()
        signal.signal(signal.SIGINT, signal.default_int_handler)
    
    signal.signal(signal.SIGINT, _on_sigint)
```

首次 Ctrl+C → 设置中断标记，当前工具执行完毕后停止
再次 Ctrl+C → 默认行为（退出程序）

中断后的处理：
1. 当前正在执行的工具收到 `_interrupted` 标记
2. 未执行的 tool_calls（同一批 AI 回复中的后续调用）被标记为 `skipped`
3. 消息历史中补全 `skipped` 消息，防止 API 调用时 400 错误
4. 返回 `【用户中断】`

---

## Trace 记录与进化集成

每次 `run()` 启动时自动创建 `TraceRecorder`，记录运行全过程的证据：

```
run() 开始 → 创建 Trace（记录 project_id/模型/输入/工具 Schema 哈希）
  → 每个工具调用：记录 tool_call_id + 输入 + 输出 + 状态
  → run() 结束：标记 completed/failed/interrupted
  → 成功时：自动调用 ExperienceDistiller 提炼进化候选
```

Trace 写入 `data/traces/{project_id}/{run_id}/trace.json`，使用原子写入确保异常退出不丢失。

成功 Trace 完成时，`ExperienceDistiller.distill()` 自动生成进化候选，AI 可通过查询工具查看。

## 后台 Job 与断线续跑

Web 模式不再把 Agent 生命周期绑定到单次 SSE 请求：

```text
POST /api/jobs
  → 创建持久化 Job
  → 后台线程运行 Agent
  → 事件写入 data/jobs/{job_id}/events.jsonl

GET /api/jobs/{job_id}/events?after={event_id}
  → 重放未消费事件
  → 持续订阅新事件
```

页面刷新或网络断开只关闭事件订阅，不调用 `agent.interrupt()`。前端保存 `job_id` 和最后事件序号，恢复后从断点继续订阅。

只有显式调用取消接口、CLI 按 Ctrl+C 或后端进程退出才会停止 Agent。当前 Agent、Trial 和 Plan 状态仍为共享状态，因此服务器限制同一时刻只能运行一个 Agent Job。

后端进程重启后，未完成 Job 会标记为 `orphaned`。已提交到远程调度系统的 WRF/PALM 作业可能仍在运行，可通过新任务检查并继续。

---

## 设计要点总结

| 设计决策 | 选择 | 原因 |
|----------|------|------|
| 工具调用循环 | 手动实现（非 agno 黑盒） | 需要中断、Plan 校验、自动分析等插桩 |
| 消息历史 | 不裁剪 | WRF 任务对话量远小于 128K |
| 温度策略 | 工具选择 0.1，最终回复 0.7 | 工具选择需确定性，回复需自然度 |
| Provider | 当前固定 OpenAI | 通过 base_url 支持国内兼容 API；Anthropic 适配层已完成 |
| Plan 校验 | 执行类工具前强制检查 | 防止 AI 跳过规划直接操作 |
| Q-Loop | 质量门失败自动计数 + escalation | 防止无限重试，及时人工介入 |
| DSL 清理 | 用正则清除 `<DSML>` / `<invoke>` 标签 | LLM 偶尔输出 DSL 标记干扰最终回复 |
| 模式切换 | normal / qa | 区分"执行任务"和"回答提问" |

> ![多轮 Trial](../assets/image/agent-04-multi-turn_zh.png)
> *图：多轮 Trial 循环——AI 自主迭代优化参数*
