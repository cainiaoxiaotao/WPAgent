# 提交边界规划

本文用于把当前大规模重构拆成可审查、可回退、可解释的 Git 提交组。

## 总原则

不要直接执行：

```bash
git add .
```

当前工作区同时包含后端生命周期、Runtime、Tool 目录、Skill、前端协议、文档、测试、发布准备等多类变化。直接全部提交会导致：

| 问题 | 后果 |
| --- | --- |
| 审查困难 | 无法看清每个提交到底解决什么问题。 |
| 回退困难 | 某一部分出错时很难只回退对应改动。 |
| 发布风险高 | 旧文件、备份、实验内容容易混入公开仓库。 |
| CI 定位困难 | 测试失败时无法快速定位是哪类改动导致。 |

## 提交前必做检查

每一组提交前都建议执行：

```bash
python scripts/check_no_secrets.py
```

关键组提交后建议执行：

```bash
python -m pytest tests/test_runtime_skill_loading.py tests/test_runtime_dynamic_tools.py tests/test_runtime_lifecycle_scope.py tests/test_remote_command_policy_v4.py tests/test_config_version_lifecycle.py tests/test_conversation_records.py tests/test_main_cli.py -q
```

前端组提交后执行：

```bash
cd frontend
npm run build
```
## 推荐提交顺序

### 1. 发布与仓库卫生

建议提交名：

```text
chore: prepare repository for public release
```

包含：

| 文件 | 说明 |
| --- | --- |
| `.gitignore` | 忽略真实配置、日志、输出和运行数据。 |
| `.editorconfig` | 统一编辑器格式。 |
| `.gitattributes` | 统一换行和二进制文件规则。 |
| `.github/workflows/ci.yml` | GitHub Actions CI。 |
| `scripts/check_no_secrets.py` | 轻量敏感信息扫描。 |
| `README.md` | GitHub 首页说明。 |
| `LICENSE` | 开源许可证。 |
| `CONTRIBUTING.md` | 贡献说明。 |
| `SECURITY.md` | 安全说明。 |
| `CHANGELOG.md` | 版本记录。 |
| `config/user_config.yaml.example` | 可公开配置模板。 |

不包含：

| 文件 | 原因 |
| --- | --- |
| `config/user_config.yaml` | 真实本地配置，必须忽略。 |
| `agent/config/user_config.yaml` | 重复真实配置，必须忽略或删除。 |
| `data/` | 运行数据和私有数据。 |
| `outputs/` | 运行产物。 |

### 2. 生命周期模型和记录层

建议提交名：

```text
refactor: introduce lifecycle-centered records
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `app/common/*.py` | Project、Conversation、SimulationCase、WorkflowStep、SoftwareRun、ConfigVersion、Artifact、AgentRun、Trace 等模型和 Manager。 |
| `agent/records/*.py` | AgentRun、Conversation、Simulation、SoftwareRun、Download 等记录封装。 |
| `app/common/models.py` | 生命周期数据结构汇总。 |
| `app/common/state.py` | JSON 状态读写基础设施。 |
| `tests/test_*lifecycle*.py` | 生命周期相关测试。 |
| `tests/test_conversation_records.py` | Conversation 记录测试。 |
| `tests/test_agent_run_manager.py` | AgentRun 管理测试。 |

同时删除或替换：

| 旧文件 | 原因 |
| --- | --- |
| `app/common/case.py` | 被 `simulation_case.py` 替代。 |
| `app/common/job.py` | 旧 Job 模型被 AgentRun 替代。 |
| `app/common/plan.py` | 旧 Plan 模型被 WorkflowStep 替代。 |
| `app/common/remote.py` | 旧远程状态不再作为核心模型。 |
| `app/common/event_bus.py` | 旧事件机制已移除。 |

### 3. Runtime 主链路拆分

建议提交名：

```text
refactor: split runtime main loop into runtime_core modules
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `agent/runtime.py` | 保留 Runtime 主控制流程。 |
| `agent/runtime_core/*.py` | LLM 调用、工具执行、上下文压缩、生命周期上下文、最终回复、工作流恢复等拆分模块。 |
| `agent/provider/*.py` | LLM provider 和错误处理。 |
| `agent/output.py` | 统一日志输出。 |
| `agent/server.py` | 后端启动入口。 |
| `main.py` | CLI 入口。 |
| `tests/test_runtime_*.py` | Runtime 行为测试。 |
| `tests/test_llm_*.py` | LLM 调用和可靠性测试。 |

同时删除：

| 旧文件 | 原因 |
| --- | --- |
| `agent/context/compressor.py` | 被 `runtime_core/context_compaction.py` 替代。 |
| `agent/jobs.py` | 旧 Job 管理已迁移到 AgentRun records。 |
| `agent/storage.py` | 旧存储方式已迁移。 |

### 4. API 和 Service 层

建议提交名：

```text
refactor: add API and service layer for agent runs
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `agent/api/*.py` | FastAPI 路由。 |
| `agent/services/*.py` | AgentRun、Conversation、Artifact、Knowledge、Trace 服务层。 |
| `frontend/src/lib/api.ts` | 前端 API 协议。 |
| `frontend/src/types/index.ts` | 前端类型。 |

注意：

API 组和前端协议关系很紧密，可以与前端主协议放在同一提交，也可以拆成“后端 API”和“前端接入”两组。

### 5. Tool 目录重构

建议提交名：

```text
refactor: reorganize tools into tool groups
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `agent/tools/{group}/tools.py` | 新工具组目录。 |
| `agent/tools/group_registry.py` | Tool group 注册表。 |
| `agent/tools/__init__.py` | 统一导出。 |
| `tests/test_runtime_dynamic_tools.py` | 动态工具暴露测试。 |
| `tests/test_*tool*.py` | 工具相关测试。 |

同时删除：

| 旧文件 | 原因 |
| --- | --- |
| `agent/tools/*_tools.py` | 旧扁平工具文件被新工具组目录替代。 |
| `agent/tools/palm_tools.py` | 迁移到 `agent/tools/palm/tools.py`。 |
| `agent/tools/wrf_tools.py` | 迁移到 `agent/tools/wrf/tools.py`。 |

### 6. Skill 和能力路由

建议提交名：

```text
feat: add dynamic skill routing and workflow skills
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `skills/**` | 新 Skill 和 references。 |
| `config/system_prompt.md` | 全局动态 Skill 策略。 |
| `app/skills/loader.py` | Skill 加载器。 |
| `app/capabilities/task_routing/classifier.py` | 意图分类。 |
| `app/capabilities/task_routing/intent_rule.md` | 意图提示词。 |
| `tests/test_runtime_skill_loading.py` | Skill 加载测试。 |
| `tests/test_intent_routing_context.py` | 意图路由测试。 |

同时删除：

| 旧文件 | 原因 |
| --- | --- |
| `app/capabilities/task_routing/config/*.yaml` | 旧 YAML 路由配置已替换。 |
| `app/capabilities/*_control/engine.py` | 旧 capability engine 已迁移到 Skill + Tool。 |

### 7. WRF、PALM 和数据处理能力

建议提交名：

```text
feat: improve WRF PALM data and validation workflows
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `app/functions/provider_wrf.py` | WPS/WRF 执行和监控。 |
| `app/functions/provider_palm.py` | PALM 执行。 |
| `app/functions/provider_palm_prep.py` | PALM 数据准备。 |
| `app/functions/era5_download_service.py` | ERA5 下载和复用。 |
| `app/functions/domain_geometry.py` | domain 几何校验。 |
| `app/functions/validation/*.py` | L1～L4 和验证报告。 |
| `app/data_sources/**` | 数据源和雷达处理。 |
| `app/services/namelist_*.py` | namelist 渲染和 schema。 |
| `tests/test_wrf_*.py`、`tests/test_palm_*.py`、`tests/test_radar_fdda.py` | 相关测试。 |

注意：

这组最容易受真实远程环境影响，提交前至少跑本地单元测试；正式发布前还应人工跑一次 smoke test。

### 8. 前端协议和界面

建议提交名：

```text
feat: update frontend for lifecycle agent runs
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `frontend/src/**` | 前端对话、文档、日志、设置、侧边栏。 |
| `frontend/public/**` | Logo 和静态资源。 |
| `frontend/src-tauri/icons/**` | 桌面图标。 |

验证：

```bash
cd frontend
npm run build
```

注意：

若 `frontend/src-tauri/icons/**` 是自动生成且体积较大，可以单独一个提交；若暂时不发布桌面版，也可以先不加入。

### 9. 文档重构

建议提交名：

```text
docs: rebuild user design runbook and developer docs
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `docs/user/**` | 使用指南。 |
| `docs/design/**` | 设计文档。 |
| `docs/runbooks/**` | 运行手册。 |
| `docs/dev/**` | 开发文档。 |
| `docs/assets/images/**` | 文档图片。 |
| `docs/assets/diagram-prompts.md` | 图示提示词。 |

同时删除：

| 旧文件 | 原因 |
| --- | --- |
| `docs/user/01-*.md` 等旧编号文档 | 已由新版结构替代。 |
| `docs/dev/01-*.md` 等旧编号文档 | 已由新版结构替代。 |
| `docs/refactor/**` | 重构讨论文档不适合作为正式用户文档发布。 |

### 10. 测试整理

建议提交名：

```text
test: update tests for lifecycle runtime architecture
```

包含：

| 文件范围 | 说明 |
| --- | --- |
| `tests/test_*.py` 新增和修改 | 新生命周期、Runtime、Tool、Skill、前端协议相关测试。 |

同时删除：

| 旧测试 | 原因 |
| --- | --- |
| `tests/test_job_*.py` | 旧 Job 概念已移除。 |
| `tests/test_plan_control_tools.py` | 旧 Plan 工具已移除。 |
| `tests/test_*control_tools.py` | 旧 control tool 已迁移。 |

## 特别注意的文件

### `configs/` 和 `config/` 下的示例配置

当前很多 `namelist.wps`、`palmpy.ini`、`wrf4palm.ini` 文件只做了脱敏替换。它们是否应该发布，需要单独判断：

| 选择 | 适用情况 |
| --- | --- |
| 提交脱敏后的示例配置 | 如果它们是 WPAgent 的模板、测试案例或经验库输入。 |
| 移到 `examples/` | 如果它们只是示例，不应混在运行配置目录。 |
| 忽略或删除 | 如果它们只是个人历史实验配置。 |

建议发布前单独审查 `configs/`，不要和核心代码混在同一提交。

### `knowledge/experience/`

经验文件可以发布，但要确认：

| 检查 | 说明 |
| --- | --- |
| 无用户名和内网路径 | 已做基础脱敏，但仍建议人工读一遍。 |
| 不包含私有数据摘要 | 不能泄露未公开实验数据。 |
| 对别人有复用价值 | 太个人化的实验记录可以移到本地知识库。 |

### `frontend/src-tauri/icons/`

图标可以发布，但最好确认：

| 检查 | 说明 |
| --- | --- |
| 是否确认为最终品牌图标 | 若还只是临时图标，可先不发。 |
| 文件数量是否合理 | 移动端图标多是正常现象。 |

## 发布前建议命令

只查看将被 Git 管理的文件：

```bash
git ls-files -co --exclude-standard
```

确认真实配置被忽略：

```bash
git check-ignore -v config/user_config.yaml agent/config/user_config.yaml
```

敏感信息扫描：

```bash
python scripts/check_no_secrets.py
```

核心测试：

```bash
python -m pytest tests/test_runtime_skill_loading.py tests/test_runtime_dynamic_tools.py tests/test_runtime_lifecycle_scope.py tests/test_remote_command_policy_v4.py tests/test_config_version_lifecycle.py tests/test_conversation_records.py tests/test_main_cli.py -q
```

前端构建：

```bash
cd frontend
npm run build
```
