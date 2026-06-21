# Legacy → New Architecture Mapping

> 本文档将当前 WPAgent V4 的"旧架构"（flat tool registration + global state + heavy system prompt）映射到目标"新架构"（21 Skills + Capability Module System + 4-layer abstraction）。用于指导重构决策：哪些代码可复用、哪些需迁移、哪些可废弃。

---

## 1. 当前目录结构与目标映射

```
code/V4/                          │  目标映射
├── main.py                       │  → 保持入口，简化工具注册（从 flat list 改为 group registry）
├── config/
│   ├── system_prompt.md          │  → 大幅精简，拆分到 Capability config/ 和 Skills 文档
│   ├── user_config.yaml          │  → 保持，增加 case_id/plan_id/remote_job_id 等配置项
│   ├── agent_config.yaml         │  → 当前 V4 未发现；如果后续出现，应合并到 user_config.yaml
│   └── sources/                  │  → 保持，data_source 模块直接读取
├── agent/                        │  AI 大脑层
│   ├── runtime.py                │  → 保持 WpaAgent 主循环，在其前置阶段接入 SimulationIntentRouter
│   ├── brain.py                  │  → 当前 V4 未发现；如果后续出现，应与 runtime.py 合并或废弃
│   ├── events.py                 │  → 保持，事件发射桥接
│   ├── storage.py               │  → 扩展为 project/case/artifact 三层持久化
│   ├── jobs.py                  │  → 保持，JobManager 直接对应 job_control
│   ├── server.py                │  → 保持，API server 模式
│   ├── provider/                │  → 保持，Provider 抽象
│   │   ├── base.py              │  → 保持
│   │   ├── openai.py            │  → 保持
│   │   └── anthropic.py         │  → 保持
│   ├── planning/                │  → 废弃或重构
│   │   ├── planner.py           │  → → skill-tool: simulation-planning
│   │   ├── tracker.py           │  → → skill-tool: simulation-planning
│   │   ├── validators.py        │  → → Capability 内部模块
│   │   └── reflector.py         │  → → skill-tool: experience-and-evolution
│   ├── evolution/               │  → → skill-tool: experience-and-evolution
│   │   ├── distiller.py         │  → 保持
│   │   ├── provenance.py        │  → 保持
│   │   ├── skill_registry.py    │  → 保持
│   │   └── trace_store.py       │  → 保持
│   ├── context/                 │  → → Capability 上下文管理
│   │   └── compressor.py        │  → 保持
│   └── tools/                   │  → 保留为 LLM 可见的薄 facade；核心逻辑迁移到 app/capabilities/
│       ├── wrf_tools.py         │  → 拆分到 wrf-* 和 palm-driver-generation 多个 Capability
│       ├── palm_tools.py        │  → 拆分到 palm-* 多个 Capability
│       ├── validation_tools.py  │  → 拆分到 wrf-output-validation / palm-output-validation
│       ├── knowledge_tools.py   │  → → knowledge_control
│       ├── data_tools.py        │  → → data_control
│       ├── data_source_tools.py │  → → data_control
│       ├── download_tools.py    │  → → data_control
│       ├── execution_tools.py   │  → → plot_control / visualization-and-reporting 的代码执行辅助
│       ├── qloop_tools.py       │  → 拆分到 palm-diagnosis-and-repair / wrf-diagnosis-and-repair
│       ├── radar_tools.py       │  → → data-preparation
│       ├── obsgrid_tools.py     │  → → data-preparation
│       ├── evolution_tools.py   │  → → experience-and-evolution
│       ├── web_tools.py         │  → → web_control
│       ├── debug_tools.py       │  → → 辅助，不映射到正式 Capability
│       ├── plot_prompts.py      │  → → visualization-and-reporting
│       └── diagnose_palm_log.py │  → → palm-diagnosis-and-repair
├── app/                          │  工具函数层
│   └── functions/               │  → 拆分到 Capability/Service 目录
│       ├── provider_wrf.py      │  → → wrf-execution
│       ├── provider_palm.py     │  → → palm-execution
│       ├── provider_palm_prep.py│  → → palm-driver-generation/palmpy-workflow
│       ├── provider_data.py     │  → → data-preparation
│       ├── check_remote_env.py  │  → → wrf-execution / palm-execution
│       ├── validate_namelist.py │  → → wrf-namelist-validation
│       ├── validate_wrf.py      │  → → wrf-output-validation
│       ├── validation/          │  → → wrf-output-validation / palm-output-validation
│       ├── extract_metrics.py   │  → → visualization-and-reporting
│       ├── guard_check.py       │  → → wrf-output-validation / palm-output-validation
│       ├── requirement.py       │  → → simulation-planning / wrf-output-validation
│       ├── domain_geometry.py   │  → → wrf-namelist-generation
│       ├── error_analyzer.py    │  → → wrf-diagnosis-and-repair / palm-diagnosis-and-repair
│       ├── apply_decision.py    │  → → wrf-diagnosis-and-repair
│       ├── tool_output_summarizer.py │ → 辅助，保持
│       └── era5_download_service.py  │ → → data-preparation
│   └── services/
│       ├── namelist_renderer.py │  → → wrf-namelist-generation / palm-namelist-generation
│       └── ssh_skill_client.py  │  → → remote_control / common ssh client
├── knowledge/                    │  → 知识库，保持
│   ├── physics/
│   ├── namelist/
│   ├── troubleshooting/
│   └── experience/
└── data/                         │  运行时数据
    ├── projects/                 │  → 保持，作为 artifact 存储根目录
    ├── sources/                  │  → 保持
    ├── plots/                    │  → → visualization-and-reporting
    ├── state/                    │  → 废弃（合并到 projects/*/state.json）
    ├── logs/                     │  → 保持
    └── memory/                   │  → 保持
```

---

## 2. 工具注册链映射

### 当前注册链（main.py L176-192）

```python
from agent.tools.wrf_tools import WRF_TOOLS       # 16 tools
from agent.tools.palm_tools import PALM_TOOLS       # 20 tools
from agent.tools.knowledge_tools import KNOWLEDGE_TOOLS  # 7 tools
from agent.tools.data_tools import DATA_TOOLS        # 2 tools
from agent.tools.debug_tools import DEBUG_TOOLS      # ~3 tools
from agent.tools.validation_tools import VALIDATION_TOOLS  # 1 tool (validate_output)
from agent.tools.execution_tools import EXECUTION_TOOLS   # ~3 tools
from agent.tools.data_source_tools import DATA_SOURCE_TOOLS  # ~4 tools
from agent.tools.radar_tools import RADAR_TOOLS      # ~3 tools
from agent.tools.obsgrid_tools import OBSGRID_TOOLS   # ~1 tool
from agent.tools.download_tools import DOWNLOAD_TOOLS  # ~3 tools
from agent.tools.evolution_tools import EVOLUTION_TOOLS  # ~4 tools
from agent.tools.web_tools import WEB_TOOLS          # ~3 tools
from agent.tools.qloop_tools import QLOOP_TOOLS       # ~2 tools
from agent.planning import PLANNING_TOOLS             # ~4 tools

all_tools = WRF_TOOLS + PALM_TOOLS + ...  # ~74 tools flat list
```

**问题**：74 个工具平铺注册，每次 LLM 调用都把全部 schema 发给 API。

### 目标注册链

```python
# 改造后：按 Skill 分组，通过 SimulationIntentRouter 按需发送
# Capability 不直接使用 @tool 装饰器。
# LLM 可见的 high-level control tools 保留在 agent/tools/，作为薄 facade 调用 Capability。

case_control:      # 项目/案例管理
  - create_case
  - get_case_info
  - list_cases
  - update_case_status

plan_control:      # 计划管理
  - decompose_task → 改为 create_plan
  - update_step_status → 改为 update_plan_step
  - get_plan_status → 改为 get_plan

artifact_control:  # 产物管理
  - list_artifacts
  - get_artifact
  - register_artifact
  - verify_artifact

data_control:      # 数据管理
  - check_data_source  → 保持
  - upload_data        → 保持
  - fetch_data         → 保持
  - list_sources       → 保持

wrf_control:       # WRF 全流程控制
  - generate_namelist
  - validate_namelist
  - run_wrf
  - monitor_wrf_job
  - collect_wrf_output
  - validate_wrf_output

palm_control:      # PALM 全流程控制
  - generate_palm_drivers  # 统一入口，选择 backend
  - generate_palm_namelist
  - run_palm
  - monitor_palm_job
  - collect_palm_output
  - validate_palm_output

job_control:       # 作业管理
  - create_job
  - get_job_status
  - cancel_job

remote_control:    # 远程服务器管理
  - check_remote_env
  - run_remote_command  # 受 allowlist / stage policy 限制，不等同于 debug_tools.ssh_execute
  - upload_file
  - download_file

knowledge_control: # 知识库
  - query_knowledge
  - search_knowledge
  - write_experience

simulation_status: # 整体状态
  - get_case_status
  - get_workflow_status

web_control:       # 联网
  - web_search
  - fetch_webpage
  - browser_read_page

plot_control:      # 图表
  - generate_plots
  - execute_python

evolution_control: # 进化
  - list_evolution_candidates
  - list_skills
  - evaluate_candidate

# publish_skill / rollback_skill 不暴露给 LLM，仅作为人工审核后的内部管理能力
```

---

## 3. Prompt 路径映射

### 当前（main.py L27-71）

```
config/system_prompt.md (1079 行)
  ↓ Template.safe_substitute()
  ↓ 注入到 WpaAgent._base_system_prompt
  ↓ 每次 run() 传给 LLM 作为 system message
```

**问题**：~15K tokens 每次发送，包含 WRF/PALM 完整流程、决策树、验证规则、few-shot 示例。

### 目标

```
config/system_prompt.md  →  大幅精简到核心角色定义 + 路由规则（~2K tokens）
                              ├─ 角色定位：WPAgent 身份
                              ├─ 路由规则：如何选择 Skill
                              ├─ 沟通规范：回复格式要求
                              └─ 安全规则：成本、权限、中断

每个 Capability config/  →  承载领域知识和验证规则
   └─ required_variables.yaml
   └─ physical_ranges.yaml
   └─ validation_rules.yaml
   └─ objective_requirements.yaml

Skills 文档（docs/refactor/skills/） →  由 Skill/Prompt loader 按需加载；knowledge_control 只负责知识库检索
   └─ simulation-planning.md
   └─ wrf-namelist-generation.md
   └─ ...
```

---

## 4. 状态管理映射

### 当前（全局模块变量）

```python
# agent/tools/wrf_tools.py
_TRIAL_STATE: dict[str, dict] = {}     # 工具间共享上下文

# agent/planning/planner.py
_PLAN_STATE: dict[str, dict] = {}      # 计划状态

# agent/storage.py
_PROJECTS_ROOT → data/projects/{project_id}/
  ├─ state.json  # 存储 trial_counter, trial_state, plan_state
  └─ trials/
```

**问题**：`_TRIAL_STATE` 和 `_PLAN_STATE` 是模块级全局变量，进程内全局共享，无法多用户隔离。

### 目标

```
data/projects/{project_id}/
  ├─ state.json                    # 项目级元数据（持久化）
  ├─ cases/{case_id}/
  │   ├─ state.json                # case 级状态
  │   ├─ plan.json                 # 当前 stage plan
  │   ├─ sessions/                 # session 轨迹
  │   ├─ wrf/
  │   │   ├─ config/               # namelist 配置
  │   │   ├─ runs/{wrf_run_id}/
  │   │   └─ artifacts/            # 登记后的 artifacts
  │   ├── palm/
  │   │   ├── config/              # PALM namelist
  │   │   ├── drivers/             # PALM driver artifacts
  │   │   │   ├── static/{artifact_id}/
  │   │   │   └── dynamic/{artifact_id}/
  │   │   ├── runs/{palm_run_id}/
  │   │   └── artifacts/           # 验证后的 PALM 输出
  │   └── validation/              # 验证 artifact
  │       └── {artifact_id}/
  ├── registry/
  │   └── issue_resolution.json    # Stage Issue Registry
  └── plan_{plan_id}/
      └── stages/
```

---

## 5. Artifact 管理映射

### 当前

```python
# 轻量的 artifact 概念：部分工具（如 validate_wrf）使用 artifact_id，
# 但未统一管理。_tool_cache 用于幂等缓存。
_TRIAL_STATE["_tool_cache"][cache_key] = result
```

### 目标

```python
# 统一 artifact 管理
artifact_control.register_artifact(
    case_id="chengdu_heat_202407",
    artifact_type="palm_output_validation",
    artifact_id="palm_output_validation_v1",
    path="data/projects/.../validation/palm_output_validation_v1/",
    provenance={
        "source_wrf_run_id": "wrf_run_001_...",
        "source_palm_run_id": "palm_run_001_...",
    },
    contract_version="palm_output_validation_contract_v1",
)
```

Artifact 类型对照：

| 新架构 Artifact 类型 | 旧代码产物 | 对应后端路径 |
|---|---|---|
| `wrf_namelist_config` | `generate_namelist` → config_dir/ | 项目 config/ |
| `wrf_namelist_validation` | `validate_namelist_config` 结果 | 项目 config/ |
| `wrf_run_output` | `run_wrf` 远程产物 | 远程 wrf_run/ |
| `wrf_output_validation` | `validate_wrf` 结果 | 项目 validation/ |
| `era5_artifact` | `download_wrf_input` 产物 | data/sources/wrf_input/ |
| `static_driver` (driver_contract_v1) | `run_palmpy` 产物 | palm/drivers/static/ |
| `dynamic_driver` (driver_contract_v1) | `run_wrf4palm` 产物 | palm/drivers/dynamic/ |
| `palm_namelist_config` | `generate_palm_namelist` 产物 | palm/config/ |
| `palm_run_output` | `run_palm` 产物 | 远程 palm_run/ |
| `palm_output_validation` | `validate_palm_output` 结果 | 项目 validation/ |
| `visualization_report` | `generate_plots` 产物 | data/plots/ |

---

## 6. 远程/断连恢复映射

### 当前

```python
# agent/tools/wrf_tools.py
# 通过 _ssh_connect() → get_shared_client(ssh_alias) 建立连接
# 每次工具调用直接 SSH，通过 _tool_cache 实现幂等

# agent/runtime.py WpaAgent.run()
# 无显式恢复机制 --resume 只是重新调用 run("继续之前未完成的工作")
```

### 目标

```python
# 每个 backend run 创建独立的 build_id
# 恢复规则层次:
#   - run 级别: wrf_run_id / palm_run_id — 区分新执行和重试
#   - job 级别: job_id / remote_job_id — 绑定远程作业，支持重连
#   - artifact 级别: artifact_id — 通过校验和和 manifest 验证

# 恢复决策流:
#   session resume
#     → 读取 case/state.json 和 plan.json
#     → 判断当前 stage 和已完成步骤
#     → 从断点继续（跳过已完成且验证通过的 artifact）
```

---

## 7. 旧 Tool → 新 Tool Group 映射

| 旧工具名 | 当前文件 | 新 Tool Group | 说明 |
|---|---|---|---|
| `run_wrf` | wrf_tools.py | `wrf_control` | |
| `generate_namelist` | wrf_tools.py | `wrf_control` | |
| `validate_namelist_config` | wrf_tools.py | `wrf_control` | |
| `apply_changes` | wrf_tools.py | `wrf_control` | |
| `check_remote_env` | wrf_tools.py | `remote_control` | |
| `check_wrf_job` | wrf_tools.py | `wrf_control` | |
| `download_trial` | wrf_tools.py | `wrf_control` | |
| `extract_metrics` | wrf_tools.py | `plot_control` | |
| `check_guard` | wrf_tools.py | `wrf_control` | 或 `palm_control` |
| `check_requirement` | wrf_tools.py | `wrf_control` | 或 `palm_control` |
| `generate_plots` | wrf_tools.py | `plot_control` | |
| `validate_wrf` | wrf_tools.py | `wrf_control` | |
| `inspect_wrfout` | wrf_tools.py | `wrf_control` | |
| `diagnose_rsl_log` | wrf_tools.py | `wrf_control` | |
| `list_trials` | wrf_tools.py | `wrf_control` | 或 `case_control` |
| `cleanup_trials` | wrf_tools.py | `wrf_control` | 或 `remote_control` |
| `generate_palmpy_config` | palm_tools.py | `palm_control` | |
| `run_palmpy` | palm_tools.py | `palm_control` | |
| `generate_wrf4palm_config` | palm_tools.py | `palm_control` | |
| `run_wrf4palm` | palm_tools.py | `palm_control` | |
| `generate_palm_namelist` | palm_tools.py | `palm_control` | |
| `run_palm` | palm_tools.py | `palm_control` | |
| `check_palm_job` | palm_tools.py | `palm_control` | |
| `download_palm_trial` | palm_tools.py | `palm_control` | |
| `inspect_palm_output` | palm_tools.py | `palm_control` | |
| `validate_palm_output` | palm_tools.py | `palm_control` | |
| `validate_palm_era5` | palm_tools.py | `palm_control` | |
| `download_dem_srtm` | palm_tools.py | `data_control` | 废弃，改用 fetch_data |
| `download_landuse_esri` | palm_tools.py | `data_control` | 废弃，改用 fetch_data |
| `download_building_osm` | palm_tools.py | `data_control` | 废弃，改用 fetch_data |
| `clip_raster` | palm_tools.py | `data_control` | |
| `reproject_vector` | palm_tools.py | `data_control` | |
| `upload_palm_data` | palm_tools.py | `data_control` | |
| `list_wrf_trials` | palm_tools.py | `palm_control` | |
| `prepare_wrf4palm_data` | palm_tools.py | `palm_control` | |
| `validate_output` | validation_tools.py | `wrf_control` / `palm_control` | 拆分为 wrf 和 palm 版本 |
| `query_knowledge` | knowledge_tools.py | `knowledge_control` | |
| `search_knowledge` | knowledge_tools.py | `knowledge_control` | |
| `write_experience` | knowledge_tools.py | `knowledge_control` | |
| `list_knowledge` | knowledge_tools.py | `knowledge_control` | |
| `user_add_knowledge` | knowledge_tools.py | `knowledge_control` | |
| `list_user_knowledge` | knowledge_tools.py | `knowledge_control` | |
| `delete_user_knowledge` | knowledge_tools.py | `knowledge_control` | |
| `check_data_source` | data_tools.py | `data_control` | |
| `upload_data` | data_tools.py | `data_control` | |
| `decompose_task` | planner.py | `plan_control` | |
| `update_step_status` | tracker.py | `plan_control` | |
| `get_plan_status` | tracker.py | `plan_control` | |
| `reflect_on_completion` | reflector.py | `plan_control` | |
| `execute_python` | execution_tools.py | `plot_control` | |
| `read_file` | debug_tools.py | `plot_control` / `debug_control` | 生产环境不应默认暴露 |
| `ssh_execute` | debug_tools.py | `remote_control` / `debug_control` | 生产环境不应默认暴露任意命令执行 |
| `edit_source_file` | debug_tools.py | `debug_control` | 仅开发模式可用，不进入正式模拟工具集 |
| `diagnose_failure` | qloop_tools.py | `wrf_control` | 或 `palm_control` |
| `get_qloop_status` | qloop_tools.py | `plan_control` | |
| `list_sources` | data_source_tools.py | `data_control` | |
| `inspect_source` | data_source_tools.py | `data_control` | |
| `fetch_data` | data_source_tools.py | `data_control` | |
| `register_source` | data_source_tools.py | `data_control` | |
| `register_radar_source` | radar_tools.py | `data_control` | |
| `convert_radar_to_obs` | radar_tools.py | `data_control` | |
| `prepare_radar_obsgrid` | obsgrid_tools.py | `data_control` | |
| `download_wrf_input` | download_tools.py | `data_control` | |
| `check_download_progress` | download_tools.py | `data_control` | |
| `list_download_jobs` | download_tools.py | `data_control` | |
| `list_evolution_candidates` | evolution_tools.py | `evolution_control` | |
| `list_skills` | evolution_tools.py | `evolution_control` | |
| `match_skills` | evolution_tools.py | `evolution_control` | |
| `evaluate_evolution_candidate` | evolution_tools.py | `evolution_control` | |
| `web_search` | web_tools.py | `web_control` | |
| `fetch_webpage` | web_tools.py | `web_control` | |
| `browser_read_page` | web_tools.py | `web_control` | |

---

## 8. 旧 Tool → Skill / Capability 映射

| Skill | 旧 Tools（来源文件） | Capability 模块 |
|---|---|---|
| `simulation-planning` | `decompose_task`, `update_step_status`, `get_plan_status`, `check_requirement` | `simulation_planning/` |
| `data-preparation` | `download_wrf_input`, `check_download_progress`, `list_download_jobs`, `check_data_source`, `fetch_data`, `list_sources`, `inspect_source`, `register_source`, `register_radar_source`, `convert_radar_to_obs`, `prepare_radar_obsgrid`, `upload_data`, `download_dem_srtm`, `download_landuse_esri`, `download_building_osm`, `clip_raster`, `reproject_vector`, `upload_palm_data` | `data_preparation/` |
| `wrf-namelist-generation` | `generate_namelist` + `app/functions/domain_geometry.py` + `app/services/namelist_renderer.py` | `wrf_namelist_generation/` |
| `wrf-namelist-validation` | `validate_namelist_config` + `app/functions/validate_namelist.py` | `wrf_namelist_validation/` |
| `wrf-execution` | `run_wrf`, `check_remote_env` + `app/functions/provider_wrf.py` + `app/services/ssh_skill_client.py` | `wrf_execution/` |
| `wrf-job-monitoring` | `check_wrf_job` + `agent/jobs.py` | `wrf_job_monitoring/` |
| `wrf-output-collection` | `download_trial`, `list_trials`, `cleanup_trials` | `wrf_output_collection/` |
| `wrf-output-validation` | `validate_wrf`, `validate_output(stage=wrf)`, `check_guard(stage=wrf)`, `inspect_wrfout` + `app/functions/validation/` | `wrf_output_validation/` |
| `wrf-diagnosis-and-repair` | `diagnose_rsl_log`, `apply_changes`, `diagnose_failure(stage=wrf)` + `app/functions/error_analyzer.py` + `app/functions/apply_decision.py` | `wrf_diagnosis_and_repair/` |
| `wrf-retry-management` | `get_qloop_status`, `decompose_task(rerun)` | `wrf_retry_management/` |
| `palm-driver-generation` | `generate_palmpy_config`, `run_palmpy`, `generate_wrf4palm_config`, `run_wrf4palm`, `prepare_wrf4palm_data`, `list_wrf_trials` + `app/functions/provider_palm_prep.py` | `palm_driver_generation/` |
| `palm-namelist-generation` | `generate_palm_namelist` + `app/services/namelist_renderer.py` | `palm_namelist_generation/` |
| `palm-namelist-validation` | `validate_namelist_config` (PALM 模式) | `palm_namelist_validation/` |
| `palm-execution` | `run_palm`, `check_palm_env` + `app/functions/provider_palm.py` | `palm_execution/` |
| `palm-job-monitoring` | `check_palm_job` + `agent/jobs.py` | `palm_job_monitoring/` |
| `palm-output-collection` | `download_palm_trial` | `palm_output_collection/` |
| `palm-output-validation` | `validate_palm_output`, `validate_palm_era5`, `inspect_palm_output`, `validate_output(stage=palm)`, `check_guard(stage=palm)` | `palm_output_validation/` |
| `palm-diagnosis-and-repair` | `diagnose_palm_log`, `diagnose_failure(stage=palm)` + `app/functions/error_analyzer.py` | `palm_diagnosis_and_repair/` |
| `palm-retry-management` | `get_qloop_status`, `decompose_task(palm_rerun)` | `palm_retry_management/` |
| `visualization-and-reporting` | `generate_plots`, `extract_metrics`, `execute_python`, `read_file`（开发/调试模式） + `agent/tools/plot_prompts.py` | `visualization_and_reporting/` |
| `experience-and-evolution` | `write_experience`, `query_knowledge`, `search_knowledge`, `list_evolution_candidates`, `list_skills`, `match_skills`, `evaluate_evolution_candidate`, `reflect_on_completion`, `user_add_knowledge`, `list_user_knowledge`, `delete_user_knowledge` + `agent/evolution/` | `experience_and_evolution/` |

---

## 9. 可复用代码（直接迁移）

| 源路径 | 目标 Capability | 说明 |
|---|---|---|
| `app/functions/provider_wrf.py` | `wrf_execution/remote_runner.py` | 核心 WRF 远程执行逻辑，最稳定 |
| `app/functions/provider_palm.py` | `palm_execution/remote_runner.py` | 核心 PALM 远程执行逻辑 |
| `app/functions/provider_palm_prep.py` | `palm_driver_generation/palmpy_workflow/runner.py` | PALMPY 远程执行 |
| `app/functions/validate_namelist.py` | `wrf_namelist_validation/rule_engine.py` | namelist 校验规则，可直接复用 |
| `app/functions/validation/*` | `wrf_output_validation/` + `palm_output_validation/` | 验证引擎模块完整、结构清晰 |
| `app/functions/domain_geometry.py` | `wrf_namelist_generation/domain_recommender.py` | 嵌套位置计算 |
| `app/functions/error_analyzer.py` | `wrf_diagnosis_and_repair/` + `palm_diagnosis_and_repair/` | 错误分析器 |
| `app/functions/apply_decision.py` | `wrf_diagnosis_and_repair/decision_manager.py` | 调参决策管理 |
| `app/functions/era5_download_service.py` | `data_preparation/era5_handler.py` | ERA5 后台下载 |
| `app/services/ssh_skill_client.py` | `common/ssh_client.py` | SSH 连接管理（核心依赖） |
| `app/services/namelist_renderer.py` | `common/namelist_renderer.py` | 模板渲染引擎 |
| `agent/evolution/*` | `experience_and_evolution/` | 经验提炼体系完整可复用 |
| `agent/storage.py` | `common/persistence.py` | 项目持久化基础 |
| `agent/jobs.py` | `common/job_manager.py` | 后台作业管理 |
| `agent/provider/*` | `common/llm_provider/` | LLM Provider 抽象 |
| `agent/context/compressor.py` | `common/context_compressor.py` | 上下文压缩 |
| `agent/events.py` | `common/event_bus.py` | 事件发射 |

---

## 10. 仅参考代码（需理解但不直接迁移）

| 源路径 | 说明 |
|---|---|
| `config/system_prompt.md`（~1079 行） | 需大量精简。工作流程模板→决策树→验证规则→few-shot → 分别迁移到 Skills 文档、Capability config、prompt template |
| `agent/tools/plot_prompts.py` | 绘图提示词库，需重构为 Capability 内部配置 |
| `agent/planning/planner.py` | `FULL_SIMULATION_STEPS` 等模板 → `simulation-planning` Capability |
| `agent/planning/validators.py` | 计划校验 → 拆分到各 Capability |
| `app/functions/guard_check.py` | 护栏规则 → `wrf_output_validation` / `palm_output_validation` |
| `app/functions/requirement.py` | 需求契约 → `simulation_planning` + `wrf_output_validation` |
| `app/functions/check_remote_env.py` | 远程环境检查 → `wrf_execution` / `palm_execution` |
| `app/functions/tool_output_summarizer.py` | 工具结果摘要 → 可考虑废弃（LLM 直接处理结果） |
| `config/sources/*.yaml` | 数据源注册 → `data_control` 的 data source registry |
| `knowledge/` 内容 | 知识库内容保持，结构可能需要调整 |

---

## 11. 可废弃代码

| 源路径 | 废弃原因 | 替代 |
|---|---|---|
| `config/agent_config.yaml` | 当前 V4 未发现该文件；如果后续出现，应避免新增第二套 Agent 配置 | 合并到 `user_config.yaml`，不要单独保留 |
| `agent/tools/debug_tools.py` | 调试工具不映射到正式 Capability | 保留但不在生产环境注册 |
| `agent/tools/diagnose_palm_log.py` | 独立文件，`palm_tools.py` 已引用它 | 合并到 `palm-diagnosis-and-repair` |
| `agent/tools/download_dem_srtm` (palm_tools.py) | 旧版，改用 `fetch_data` | 删除函数实现 |
| `agent/tools/download_landuse_esri` (palm_tools.py) | 旧版，改用 `fetch_data` | 删除函数实现 |
| `agent/tools/download_building_osm` (palm_tools.py) | 旧版，改用 `fetch_data` | 删除函数实现 |
| `agent/brain.py`（如果存在） | 与 `runtime.py` 功能重叠 | 合并或删除 |
| `data/state/` | 根目录状态文件，已改用 `data/projects/{id}/state.json` | 迁移后删除 |
| `agent/tools/wrf_tools.py` 整体 | 拆分为多个 Capability 后原文件不再存在 | 重构完成后删除 |
| `agent/tools/palm_tools.py` 整体 | 同上 | 重构完成后删除 |
| `agent/tools/obsgrid_tools.py` | `prepare_radar_obsgrid` 一个函数独立成文件不合理 | 合并到 `data-preparation` |
| `agent/tools/radar_tools.py` | 同上 | 合并到 `data-preparation` |
| `agent/tools/qloop_tools.py` | 只有 `diagnose_failure` 和 `get_qloop_status` | 拆分到对应的 diagnosis Capability |
| `agent/planning/` 整体 | 重构后 plan 由 `plan_control` 和 case state.json 管理 | 整体替换 |
| `data/config_copy/` | 配置副本目录 | 删除 |
| `agent/tools/_TRIAL_STATE` 全局变量 | 迁移到持久化 artifact 管理 | 全局查找替换 |

---

## 12. Phase 1 最小变更路径

### 第一步：公共基础设施（组合式服务，非继承体系）

```python
# code/V4/app/common/
├── project.py           # ProjectManager（从 storage.py 扩展）
├── case.py              # CaseManager（新建）
├── state.py             # StateManager（从 storage.py 提取）
├── artifact.py          # ArtifactManager（新建，统一的 artifact 管理）
├── plan.py              # PlanManager（从 planner.py 改造）
├── job.py               # JobManager（从 jobs.py 扩展）
├── remote.py            # RemoteManager（封装 ssh_skill_client）
├── models.py            # 统一数据模型
└── event_bus.py         # 从 events.py 扩展
```

### 第二步：SimulationIntentRouter

```python
# code/V4/agent/router.py
class SimulationIntentRouter:
    """根据用户输入和当前状态，路由到合适的 Skill/Capability。
    
    从旧的 _is_question() + decompose_task 两步检测，
    改为基于 stage 状态自动路由。
    """
```

### 第三步：High-Level Control Tools

```python
# 每个 control tool 作为轻量级 facade，调用 Capability
# 首批实现：
#   case_control
#   plan_control
#   artifact_control
#   simulation_status
# 这些不涉及计算逻辑，只作状态管理
```

### 第四步：按流程顺序迁移 Capability

```
Phase 1a: simulation-planning
Phase 1b: data-preparation
Phase 1c: wrf-namelist-generation → wrf-namelist-validation
Phase 1d: wrf-execution → wrf-job-monitoring → wrf-output-collection → wrf-output-validation
Phase 1e: wrf-diagnosis-and-repair → wrf-retry-management
Phase 2a: palm-driver-generation (含 palmpy-workflow + wrf4palm-workflow)
Phase 2b: palm-namelist-generation → palm-namelist-validation
Phase 2c: palm-execution → palm-job-monitoring → palm-output-collection → palm-output-validation
Phase 2d: palm-diagnosis-and-repair → palm-retry-management
Phase 3:  visualization-and-reporting
Phase 4:  experience-and-evolution
Phase 5:  simulation_status 统一状态查询入口
Phase 6:  回收废弃代码
```

### 第五步：Prompt 逐步精简

```
Round 1: 移除工作流模板（→ 改为 `query_knowledge("skills/wrf-namelist-generation")`）
Round 2: 移除决策树（→ 改为 Diagnosis & Repair Capability 的规则引擎）
Round 3: 移除验证规则（→ 改为 L1/L2/L3 config YAML）
Round 4: 保留核心角色定义 + 路由规则 + 沟通规范 + 安全规则（~1500 tokens）
```

---

## 附录：关键差异总结

| 维度 | 旧架构 | 新架构 |
|---|---|---|
| 工具注册 | 74 个 flat list，每次全部发送 | 按 Skill 分组，Router 按需选择 |
| 状态管理 | `_TRIAL_STATE` + `_PLAN_STATE` 全局变量 | `ProjectManager` + `CaseManager` 持久化 |
| Prompt | ~1079 行 system_prompt.md，~15K tokens | ~200 行核心指令，其余按需读取 |
| 验证 | `check_guard` + `check_requirement` + 手工判断 | L1/L2/L3 三阶 gate，结构化输出 |
| Artifact | `_tool_cache` 轻量缓存 | 统一 artifact_id + contract + provenance |
| 远程作业 | `_ssh_connect()` 直连 | `job_id` + `remote_job_id` 双层抽象 |
| 诊断修复 | `diagnose_rsl_log` + `apply_changes` 松散 | Diagnosis & Repair Capability + Issue Registry |
| Backend | PALMPY/WRF4PALM 硬编码在 palm_tools.py | Backend Registry 可扩展 |
| ID 系统 | 松散，`case_id` 可能等于 `project_id` | `project_id` / `case_id` / `run_id` / `artifact_id` 统一规范 |
| 目标范围 | 隐式，只有 trial 概念 | `target_area A` / `target_time B` / `simulation_domain C` / `simulation_time D` 显式约定 |
