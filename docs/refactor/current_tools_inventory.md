# 当前工具清单

扫描范围：`code/V4/agent/tools/` 和 `code/V4/agent/planning/` 中所有 `@tool(name=...)` 注册的工具。
总工具数：54 个（含 planning 工具 4 个）。

---

## WRF 相关（16 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `run_wrf` | `agent/tools/wrf_tools.py` | 113 | 在远程服务器执行 WPS + WRF 模拟，返回 wrfout 文件列表、域信息、分阶段状态 |
| 2 | `extract_metrics` | `agent/tools/wrf_tools.py` | 226 | 提取各域的温度、风速、压力等统计指标 |
| 3 | `check_guard` | `agent/tools/wrf_tools.py` | 260 | 护栏检查：NaN / CFL 不稳定 / 物理范围越界 |
| 4 | `check_requirement` | `agent/tools/wrf_tools.py` | 342 | 对照用户需求契约检查模拟结果 |
| 5 | `generate_plots` | `agent/tools/wrf_tools.py` | 427 | 获取绘图建议（含自然语言提示词），有 recommend/interactive/catalog 三种模式 |
| 6 | `validate_wrf` | `agent/tools/wrf_tools.py` | 606 | WRF 数据完整性校验（大小/行数/变量存在性） |
| 7 | `apply_changes` | `agent/tools/wrf_tools.py` | 645 | 记录参数修改决策，仅改内存中参数字典，不写 namelist 文件 |
| 8 | `generate_namelist` | `agent/tools/wrf_tools.py` | 805 | 生成 namelist.input 和 namelist.wps（含 io_form 自动修正） |
| 9 | `validate_namelist_config` | `agent/tools/wrf_tools.py` | 1341 | 程序化校验 namelist 配置的所有硬性约束（嵌套/配对/io/稳定性） |
| 10 | `check_remote_env` | `agent/tools/wrf_tools.py` | 1401 | 预检远程环境：ERA5 数据、VTable、可执行文件、磁盘空间 |
| 11 | `download_trial` | `agent/tools/wrf_tools.py` | 1445 | 将远程 trial 目录下载到本地 |
| 12 | `check_wrf_job` | `agent/tools/wrf_tools.py` | 1577 | 轮询 WRF 远程作业状态，检测是否完成或崩溃 |
| 13 | `list_trials` | `agent/tools/wrf_tools.py` | 1665 | 列出项目的所有 trial 目录及状态 |
| 14 | `cleanup_trials` | `agent/tools/wrf_tools.py` | 1723 | 清理本地和远程的旧 trial 目录 |
| 15 | `inspect_wrfout` | `agent/tools/wrf_tools.py` | 1793 | 列出 wrfout 文件中可用变量 |
| 16 | `diagnose_rsl_log` | `agent/tools/wrf_tools.py` | 1856 | 分析 rsl.error.0000 日志，自动识别 WRF 崩溃原因 |

---

## PALM 相关（20 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `generate_palmpy_config` | `agent/tools/palm_tools.py` | 304 | 生成 palmpy.ini 配置文件 |
| 2 | `generate_wrf4palm_config` | `agent/tools/palm_tools.py` | 440 | 生成 wrf4palm.ini 配置 |
| 3 | `generate_palm_namelist` | `agent/tools/palm_tools.py` | 530 | 生成 palm_p3d namelist |
| 4 | `check_palm_env` | `agent/tools/palm_tools.py` | 610 | 预检 PALM/PALMPY/WRF4PALM 远程环境 |
| 5 | `run_palmpy` | `agent/tools/palm_tools.py` | 703 | 远程执行 PALMPY 预处理 |
| 6 | `run_wrf4palm` | `agent/tools/palm_tools.py` | 746 | 远程执行 WRF4PALM 插值 |
| 7 | `run_palm` | `agent/tools/palm_tools.py` | 788 | 远程执行 PALM 大涡模拟 |
| 8 | `check_palm_job` | `agent/tools/palm_tools.py` | 851 | 轮询 PALM 远程作业状态 |
| 9 | `download_palm_trial` | `agent/tools/palm_tools.py` | 935 | 下载 PALM 结果到本地 |
| 10 | `inspect_palm_output` | `agent/tools/palm_tools.py` | 1036 | 检查 PALM NetCDF 输出中的变量和维度 |
| 11 | `validate_palm_output` | `agent/tools/palm_tools.py` | 1099 | 验证 PALM 输出完整性（文件存在/维度和变量） |
| 12 | `validate_palm_era5` | `agent/tools/palm_tools.py` | 1179 | PALM 输出与 ERA5/WRF 交叉验证 |
| 13 | `download_dem_srtm` | `agent/tools/palm_tools.py` | 1306 | 下载 SRTM DEM 数据（旧版，建议改用 fetch_data） |
| 14 | `download_landuse_esri` | `agent/tools/palm_tools.py` | 1352 | 下载 ESRI 土地利用数据（旧版） |
| 15 | `download_building_osm` | `agent/tools/palm_tools.py` | 1394 | 下载 OSM 建筑物数据（旧版） |
| 16 | `clip_raster` | `agent/tools/palm_tools.py` | 1439 | 按边界裁剪栅格文件 |
| 17 | `reproject_vector` | `agent/tools/palm_tools.py` | 1477 | 矢量文件坐标重投影 |
| 18 | `upload_palm_data` | `agent/tools/palm_tools.py` | 1511 | 上传 GIS 数据到远程服务器 |
| 19 | `list_wrf_trials` | `agent/tools/palm_tools.py` | 1571 | 列出可用的 WRF trial 目录供用户选择 |
| 20 | `prepare_wrf4palm_data` | `agent/tools/palm_tools.py` | 1645 | 复制 wrfout 到 WRF4PALM 输入目录 |

---

## 知识库相关（7 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `query_knowledge` | `agent/tools/knowledge_tools.py` | 61 | 查询知识库，获取特定主题的详细知识 |
| 2 | `search_knowledge` | `agent/tools/knowledge_tools.py` | 99 | 按关键词搜索知识库 |
| 3 | `write_experience` | `agent/tools/knowledge_tools.py` | 170 | 将解决过的问题写入经验知识库 |
| 4 | `list_knowledge` | `agent/tools/knowledge_tools.py` | 263 | 列出知识库索引 |
| 5 | `user_add_knowledge` | `agent/tools/knowledge_tools.py` | 313 | 用户手动添加知识条目 |
| 6 | `list_user_knowledge` | `agent/tools/knowledge_tools.py` | 378 | 列出用户添加的知识 |
| 7 | `delete_user_knowledge` | `agent/tools/knowledge_tools.py` | 411 | 删除用户添加的知识条目 |

---

## 数据相关（2 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `check_data_source` | `agent/tools/data_tools.py` | 11 | 检查气象数据源是否可用（远程 → 本地 → 返回状态） |
| 2 | `upload_data` | `agent/tools/data_tools.py` | 28 | 将本地气象数据上传到远程服务器 |

---

## 进化 / Evolution 相关（4 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `list_evolution_candidates` | `agent/tools/evolution_tools.py` | 18 | 列出等待评测/已批准/已发布/已拒绝的候选经验 |
| 2 | `list_skills` | `agent/tools/evolution_tools.py` | 30 | 列出通过评测并发布的 Skill |
| 3 | `match_skills` | `agent/tools/evolution_tools.py` | 42 | 根据任务条件匹配已发布 Skill |
| 4 | `evaluate_evolution_candidate` | `agent/tools/evolution_tools.py` | 60 | 运行确定性回归评测 |

---

## 联网搜索相关（3 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `web_search` | `agent/tools/web_tools.py` | 61 | 搜索互联网，返回标题/URL/摘要列表 |
| 2 | `fetch_webpage` | `agent/tools/web_tools.py` | 156 | 下载并提取网页正文（普通 HTTP） |
| 3 | `browser_read_page` | `agent/tools/web_tools.py` | 235 | 通过 Playwright 浏览器读取 JS 动态页面内容 |

---

## 雷达相关（2 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `register_radar_source` | `agent/tools/radar_tools.py` | 48 | 注册 CDWL 激光雷达数据源（目录和站址） |
| 2 | `convert_radar_to_obs` | `agent/tools/radar_tools.py` | 210 | 将雷达 CSV 转换为 WPAgent 风廓线中间格式 |

---

## 数据源注册表（4 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `list_sources` | `agent/tools/data_source_tools.py` | 29 | 列出所有可用数据源（按 data_type 过滤） |
| 2 | `inspect_source` | `agent/tools/data_source_tools.py` | 65 | 查看某数据源的完整配置信息 |
| 3 | `fetch_data` | `agent/tools/data_source_tools.py` | 118 | 通用数据获取工具，自动匹配 handler |
| 4 | `register_source` | `agent/tools/data_source_tools.py` | 194 | 注册新发现的数据源到用户源列表 |

---

## OBSGRID / 观测网格（1 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `prepare_radar_obsgrid` | `agent/tools/obsgrid_tools.py` | 184 | 风廓线 + met_em 气压插值 → OBS_DOMAIN 文件 |

---

## 数据下载（3 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `download_wrf_input` | `agent/tools/download_tools.py` | 17 | 提交 ERA5 数据下载（后台子进程，立即返回 job_id） |
| 2 | `check_download_progress` | `agent/tools/download_tools.py` | 67 | 查询后台下载任务的进度 |
| 3 | `list_download_jobs` | `agent/tools/download_tools.py` | 94 | 列出所有下载任务（含已完成和失败的） |

---

## 绘图 / 可视化（1 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `execute_python` | `agent/tools/execution_tools.py` | 91 | 在 agent 进程中执行 Python 代码（预导入科学计算库），用于 ad-hoc 分析和绘图 |

---

## 远程 / 文件 / 调试（3 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `read_file` | `agent/tools/debug_tools.py` | 14 | 读取项目目录下的本地文本文件（安全限制：不得越出 V4 目录） |
| 2 | `ssh_execute` | `agent/tools/debug_tools.py` | 46 | 在远程服务器上执行任意 shell 命令 |
| 3 | `edit_source_file` | `agent/tools/debug_tools.py` | 100 | 修改 WPAgent 自身的源代码文件（高风险工具） |

---

## Q-Loop 质量闭环（2 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `diagnose_failure` | `agent/tools/qloop_tools.py` | 57 | 质量门不通过后统一诊断入口（三层诊断：规则→知识库→LLM） |
| 2 | `get_qloop_status` | `agent/tools/qloop_tools.py` | 362 | 查询当前 plan 的 Q-Loop 状态（重试次数/历史/escalation） |

---

## 验证（1 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `validate_output` | `agent/tools/validation_tools.py` | 86 | 统一验证入口，覆盖 WRF/PALM 的 L1/L2/L3 验证 |

---

## 规划 / Planning（4 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `decompose_task` | `agent/planning/planner.py` | 293 | 任务分解：将用户需求分解为有序步骤列表 |
| 2 | `update_step_status` | `agent/planning/tracker.py` | 49 | 更新执行步骤状态（in_progress/completed/failed） |
| 3 | `get_plan_status` | `agent/planning/tracker.py` | 259 | 查看当前 plan 进度及各步骤状态 |
| 4 | `reflect_on_completion` | `agent/planning/reflector.py` | 33 | 任务完成后回顾总结，更新优化记录 |

---

## PALM 日志诊断（1 个）

| # | Tool 名称 | 所在文件 | 行号 | 简要职责 |
|---|-----------|---------|------|---------|
| 1 | `diagnose_palm_log` | `agent/tools/diagnose_palm_log.py` | 101 | 解析 PALM 日志（RUN_CONTROL/stdout），自动识别崩溃原因 |

---

## 汇总统计

| 类别 | 数量 | 文件 |
|------|------|------|
| WRF 相关 | 16 | `agent/tools/wrf_tools.py` |
| PALM 相关 | 20 | `agent/tools/palm_tools.py` |
| PALM 日志诊断 | 1 | `agent/tools/diagnose_palm_log.py` |
| 知识库 | 7 | `agent/tools/knowledge_tools.py` |
| 数据 | 2 | `agent/tools/data_tools.py` |
| 数据源注册表 | 4 | `agent/tools/data_source_tools.py` |
| 数据下载 | 3 | `agent/tools/download_tools.py` |
| OBSGRID | 1 | `agent/tools/obsgrid_tools.py` |
| 雷达 | 2 | `agent/tools/radar_tools.py` |
| 验证 | 1 | `agent/tools/validation_tools.py` |
| Q-Loop | 2 | `agent/tools/qloop_tools.py` |
| 进化 | 4 | `agent/tools/evolution_tools.py` |
| 联网搜索 | 3 | `agent/tools/web_tools.py` |
| 绘图 | 1 | `agent/tools/execution_tools.py` |
| 远程/文件/调试 | 3 | `agent/tools/debug_tools.py` |
| 规划 | 4 | `agent/planning/planner.py` + `tracker.py` + `reflector.py` |
| **合计** | **74** | 16 个文件 |
