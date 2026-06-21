# 应用层（工具函数）

## 概述

应用层是大脑层调用的具体功能实现。每个工具函数完成一个独立的业务操作，从 namelist 生成到 WRF 远程执行到结果提取。与大脑层 tools 的 JSON Schema 定义不同，应用层关注"怎么做"而非"做什么"。

核心设计原则：**函数与 AI 框架解耦**。同一函数可通过 agno tool 暴露，也可被脚本直接调用。

---

## 函数总览

| 函数 | 文件 | 职责 |
|------|------|------|
| `provider_wrf` | `app/functions/provider_wrf.py` | WPS（预处理）+ WRF 远程执行全流程 |
| `provider_palm` | `app/functions/provider_palm.py` | PALM 大涡模拟远程执行 |
| `provider_palm_prep` | `app/functions/provider_palm_prep.py` | PALMPY GIS 预处理 |
| `extract_metrics` | `app/functions/extract_metrics.py` | 从 wrfout 提取结构化指标 |
| `guard_check` | `app/functions/guard_check.py` | 安全约束验证（WRF + PALM） |
| `error_analyzer` | `app/functions/error_analyzer.py` | 错误分类与修复建议 |
| `requirement` | `app/functions/requirement.py` | 需求契约模型（WRF + PALM） |
| `validate_namelist` | `app/functions/validate_namelist.py` | namelist 参数合法性校验 |
| `validate_wrf` | `app/functions/validate_wrf.py` | wrfout 可读性验证 |
| `apply_decision` | `app/functions/apply_decision.py` | AI 决策写入 namelist 配置 |
| `check_remote_env` | `app/functions/check_remote_env.py` | 远程服务器环境状态检查 |
| `domain_geometry` | `app/functions/domain_geometry.py` | 嵌套域几何参数计算 |
| `tool_output_summarizer` | `app/functions/tool_output_summarizer.py` | 工具结果自动摘要 |
| `provider_data` | `app/functions/provider_data.py` | ERA5 数据下载与上传 |
| `validation` | `app/functions/validation/` | 模拟输出验证模块（L1/L2/L3） |
| `data_sources` | `app/data_sources/` | 数据源注册表（DEM/土地利用/建筑物/雷达等） |
| `diagnose_palm_log` | `agent/tools/diagnose_palm_log.py` | PALM 日志崩溃签名诊断 |
| `knowledge_ingestion` | `app/knowledge_ingestion/` | 外部知识自动摄取（URL/PDF/DOCX/PPTX/XLSX） |
| `web_search` | `app/web_search/` | 联网搜索（Tavily/HTTP）和 URL 安全验证 |
| `little_r` | `app/data_sources/handlers/radar/little_r.py` | 雷达风廓线 little_r 格式写入 |
| `obs_domain` | `app/data_sources/handlers/radar/obs_domain.py` | OBS_DOMAIN 文件生成和校验 |
| `pressure_interp` | `app/data_sources/handlers/radar/pressure_interp.py` | met_em 气压剖面插值到观测高度 |
| `timezone_utils` | `app/data_sources/handlers/radar/timezone_utils.py` | 雷达文件名时区解析 |

---

## 核心函数详解

### provider_wrf — WPS + WRF 执行

**文件**: `app/functions/provider_wrf.py`

WRF 模拟的完整执行链路，包含两个主要阶段：

```
provider_wrf(case_id, mode, trial_index, config_dir)
                │
    ┌───────────┴───────────────────┐
    │ mode="real"                   │ mode="reuse"
    │ 完整执行 WPS + WRF            │ 跳过 WPS，直接运行 WRF
    └───────────┬───────────────────┘
                │
    ┌───────────┴───────────┐
    │ WPS 阶段              │
    │ 1. link_grib.csh      │
    │ 2. geogrid.exe        │
    │ 3. ungrib.exe          │
    │ 4. metgrid.exe        │
    └───────────┬───────────┘
                │
    ┌───────────┴───────────────┐
    │ FDDA 预处理（新增）       │
    │ 1. 检查 obs_nudge_opt     │
    │ 2. 下载 met_em 到本地     │
    │ 3. 生成 OBS_DOMAIN* 文件  │
    │ 4. 上传 OBS_DOMAIN 到远程 │
    └───────────┬───────────────┘
                │
    ┌───────────┴───────────┐
    │ WRF 阶段              │
    │ 1. 上传 namelist      │
    │ 2. real.exe            │
    │ 3. mpirun wrf.exe      │
    │ 4. FDDA 验证（NSTA>0?）│
    │ 5. 归档到 trial 目录   │
    └───────────────────────┘
```

关键实现细节：

- **SSH 复用**: 通过 `SshSkillClient` 长连接执行远程命令，避免每次调用重建连接
- **模式选择**: `real` 模式完整执行，`reuse` 模式跳过 WPS 直接运行 WRF，`mock` 模式返回模拟结果用于测试
- **Trial 归档**: 每次运行结果归档到 `wrf_run_dir/trial_{index:03d}/` 防止覆盖
- **超时控制**: WPS 单步 3600s 超时，WRF 运行 14400s 超时
- **失败重试**: WRF 二进制执行失败时自动重试一次
- **FDDA 流水线**: WPS 完成后自动检测 `obs_nudge_opt`，如有活跃 nudging 域则下载 `met_em*` 到本地临时目录，调用 `prepare_radar_obsgrid` 生成 OBS_DOMAIN 文件并上传到远程；WRF 完成后通过 `rsl.out` 中的 `NSTA=` 验证观测数据已成功读取
- **FDDA 验证**: 搜索 `rsl.out.0000` 中的 `NSTA=`、`IN4DOB`、`ERROB`、`NUDOB`，确认观测站数 > 0

### provider_palm — PALM 执行

**文件**: `app/functions/provider_palm.py`

PALM 大涡模拟的完整执行链路：

```
provider_palm(case_id, mode, config_dir)
                │
    ┌───────────┴────────────────────┐
    │ PALM 运行                    │
    │ 1. 上传 palm.config 配置     │
    │ 2. 上传 static 文件           │
    │ 3. 执行 mpirun palm           │
    │ 4. 轮询作业进度（RUN_CONTROL） │
    │ 5. 下载结果到本地归档         │
    └────────────────────────────┘
```

进度轮询：每 30 秒检查 `RUN_CONTROL` 文件，从 `Time:` / `Progress:` 解析进度百分比，通过 `palm_progress` SSE 事件推送前端。`end_time` 从 `palm_p3d` 读取用于百分比计算。

### provider_palm_prep — PALMPY 预处理

**文件**: `app/functions/provider_palm_prep.py`

PALMPY 是独立于 WRF 的 GIS 预处理工具，生成 PALM 所需的静态输入文件（DEM、土地利用、建筑等）。

关键流程:

1. 准备配置 JSON（包含输入数据路径、要素开关等）
2. 将输入数据（DEM tiff、土地利用数据）打包为 tar.gz，通过 SSH 上传到远程，发送 `upload_progress` SSE 事件（含进度回调）
3. 执行 `palmpy run`
4. 下载生成的 static 文件到本地归档

### extract_metrics — 指标提取

**文件**: `app/functions/extract_metrics.py`

从本地 wrfout 文件中提取结构化指标。零判断——只读数据，不下结论。

```
extract_metrics(trial_dir, domains)
    │
    ├── 自动检测 wrfout_d* 文件确定可用域
    ├── 读取表面变量：T2, Q2, PSFC, U10, V10, RAINC, RAINNC
    ├── 读取垂直廓线：theta, qvapor, u, v (按气压层)
    ├── 解析 namelist.input 提取配置摘要
    └── 解析 rsl.error.0000 提取 WRF 日志（成功/CFL/崩溃）
```

返回格式：

```json
{
  "trial_dir": "data/trials/001",
  "domains": {
    "d01": {
      "readable": true,
      "surface": {
        "T2": {"min": 285.3, "max": 298.1, "mean": 291.7},
        "RAINC": {"total": 12.5}
      },
      "profile": {
        "theta_500hPa": {"min": 310.2, "max": 320.5}
      },
      "total_nan_cells": 0,
      "grid_shape": [100, 100, 40]
    }
  },
  "wrf_log": {
    "success": true,
    "cfl_count": 0,
    "timesteps": 144
  },
  "namelist_summary": {
    "time_step": 60,
    "dx": 10000
  }
}
```

### guard_check — 护栏检查

**文件**: `app/functions/guard_check.py`

硬约束安全验证。自动拒绝总是错误的模式（CFL、NaN、崩溃），软问题提交 AI 判断。

支持 WRF 和 PALM 两种模式：

**WRF 模式**（默认）：传入 extract_metrics 输出的 JSON，检查 wrfout 指标。

**PALM 模式**：直接传入 trial 目录路径，扫描 PALM 输出文件进行检查。

```
guard_check(metrics, namelist)
    │
    ├── Hard failures (自动拒绝)
    │   ├── WRF 崩溃 → critical
    │   ├── NaN 值 → critical  
    │   ├── CFL 不稳定 → high (附带自动修复建议)
    │   └── 非物理值 T2 (<150K 或 >360K) → critical
    │
    ├── Soft warnings (记录)
    │   └── 域不可读 → warning
    │
    └── Questions (提交 AI 判断)
        └── T2 偏差过大 → ask_claude: 是否合理？
```

### data_sources — 数据源注册表

**目录**: `app/data_sources/`

统一的数据获取入口，替代原来分散的 download_dem_srtm / download_landuse_esri / download_building_osm 等函数。通过 `registry.fetch_data()` 按 data_type 路由到对应 handler。

支持的 data_type：`srtm`（DEM）、`esri`（土地利用）、`osm`（建筑物）、`era5`（WRF 输入）、`cdwl`（激光雷达）。

### diagnose_palm_log — PALM 日志诊断

**文件**: `agent/tools/diagnose_palm_log.py`

对标 WRF 的 diagnose_rsl_log，解析 PALM 的 RUN_CONTROL / palm_stdout.log 自动识别崩溃原因。支持的崩溃签名：

| 签名 | 检测关键词 | 建议修复 |
|------|----------|---------|
| 湍流崩溃 | turbulence, unstable, diverging | 减小 dt / 增大摩擦项 |
| CFL 不稳定 | CFL, Courant | 将 dt 减小到 1/2 |
| 内存不足 | memory, allocation | 减小网格或增加进程 |
| 垂向网格问题 | stretch, dz | 减小拉伸因子 |
| 段错误 | segmentation fault | 检查输入文件 |
| 浮点异常 | floating point | 检查边界条件 |

### knowledge_ingestion — 外部知识摄取

**目录**: `app/knowledge_ingestion/`

将外部知识（URL/文件/文本）自动导入知识库的管道。流程：Receive → Extract → Classify → Format → Store。

```
用户提供 URL / PDF / DOCX / PPTX / XLSX / 文本
  → ingest() 按 source_type 分派提取器
  → classify_content() 关键词评分分类（namelist/physics/palm/...）
  → format_knowledge() 格式化为 YAML front-matter Markdown
  → save_knowledge() 存入 knowledge/user/{category}/{date}_{title}.md
```

支持文件类型：PDF（PyMuPDF）、DOCX（python-docx）、PPTX（python-pptx）、XLSX（openpyxl）、Markdown/TXT。旧格式 `.doc`/`.ppt` 提示用户转换。内容通过 `query_knowledge` / `search_knowledge` 后续检索。

### web_search — 联网搜索服务

**目录**: `app/web_search/`

为 AI 提供联网能力的底层服务，包含三个组件：

**SearchProvider 抽象** (`provider.py`):
- `TavilySearchProvider` — 调用 Tavily API，支持域名过滤和时效筛选
- `HttpSearchProvider` — 通用 HTTP 搜索（默认 Serper 端点）
- `from_config()` 工厂方法按配置创建对应实现

**PageFetcher** (`page_fetcher.py`):
- HTTP 页面抓取，手动 follow 重定向（最多 5 跳，每跳 SSRF 检查）
- BeautifulSoup 多策略内容提取（article 选择器 → body 回退 → 正则回退）

**URLValidator** (`url_validator.py`):
- SSRF 防御：限制 http/https 协议，拦截 localhost/私有 IP/内网地址
- DNS 解析验证，缓存最近 512 条结果
- API Key 脱敏

### 雷达 OBS 处理器

**目录**: `app/data_sources/handlers/radar/`

CDWL 激光雷达 CSV → little_r 中间格式 → WRF OBS_DOMAIN 的完整流水线：

| 文件 | 功能 |
|------|------|
| `cdwl.py` | 主 handler：解析 CSV → slant-range 转高度 AGL → 分层聚合 → 转换 MSL → 写入 `.obs` 文件 |
| `little_r.py` | `write_little_r_file()` 写入固定宽度风廓线交换格式（78 字符分隔行，FM-35 风格 16 字段数据行） |
| `pressure_interp.py` | 打开 met_em NetCDF，找到最近格点，线性插值气压到观测高度，失败时回退等压面公式 |
| `obs_domain.py` | `write_obs_domain()` 写入 WRF OBS_DOMAIN 格式 / `validate_obs_domain()` 校验记录边界、时间戳、气压量纲和 QC 码 |
| `timezone_utils.py` | 文件名时间戳解析，北京时（UTC+8）→ UTC 转换 |

完整处理流程：CDWL CSV → `CdwlRadarHandler.fetch()` → `.obs` + `radar_metadata.json` → `prepare_radar_obsgrid` 工具 → `OBS_DOMAIN{domain}01` → WRF FDDA。

### error_analyzer — 错误分析器

**文件**: `app/functions/error_analyzer.py`

工具调用失败时自动分析错误并返回结构化修复建议。

支持的错误类型和检测模式：

| 错误类别 | 检测特征 | 严重级别 | 自动修复建议 |
|---------|----------|---------|------------|
| CFL 不稳定 | "cfl", "blow", "unstable" | recoverable | 减小 time_step |
| MPI 错误 | "mpi_abort", "rank", "comm" | recoverable | 检查进程数 |
| 段错误 | "segmentation fault", "sigsegv" | unrecoverable | 检查内存 |
| NaN | "nan", "floating point" | unrecoverable | 检查物理方案 |
| NetCDF | "netcdf", "hdf5" | unrecoverable | 检查输出格式 |
| SSH 连接 | "connection refused", "paramiko" | recoverable | 重试连接 |
| **PALM 湍流崩溃** | 日志"湍流崩溃" | recoverable | 减小 dt / 增大粗糙度 |
| **PALM CFL 不稳定** | "CFL" | recoverable | 减小 dt |
| **PALM 内存不足** | "内存不足" | recoverable | 减小网格 / 增加进程 |
| **PALM 垂向网格** | "垂向网格问题" | recoverable | 减小拉伸因子 |

新增 `enhance_palm_diagnosis()` 函数：在 `diagnose_palm_log()` 的基础上添加 PALM 参数修复建议（suggested_params），与 WRF 的 `enhance_rsl_diagnosis()` 对称。

### requirement — 需求契约

**文件**: `app/functions/requirement.py`

将用户自然语言需求翻译为结构化检查项。每次验证对照此契约执行。

提供 WRF 和 PALM 两种需求模型。

**WRF 需求** (`WrfRequirement`)：

```python
@dataclass
class WrfRequirement:
    domains_required: list[int]  # 必须产出的域，如 [1,2,3,4]
    inner_dx_m: int | None       # 最内层分辨率（米）
    t2_range_k: tuple | None     # 期望的 2m 温度范围
    description: str             # 用户原始需求
```

提供 `check()`, `check_metrics()`, `check_t2()` 等方法逐项验证契约是否满足。

**PALM 需求** (`PalmRequirement`)：

```python
@dataclass
class PalmRequirement:
    output_dt_sec: int | None     # 期望输出时间间隔（秒）
    required_vars: list[str] | None  # 期望包含的变量列表
```

检查 PALM 输出目录的文件时间间隔和变量完整性。

---

## 验证模块

**目录**: `app/functions/validation/`

三级验证系统，覆盖 WRF 和 PALM 输出的完整性、合理性和准确性。通过 `validate_output` 工具暴露给 AI。

### Level 1 — 数据完整性

| 范围 | WRF | PALM |
|------|-----|------|
| 远程 | wrfout 存在性/大小/ncdump/rsl 日志 | .nc 文件存在性/数量/ncdump/RUN_CONTROL |
| 本地 | xarray 变量/NaN/全零 | xarray 变量/NaN/全零 |

### Level 2 — 物理合理性

始终本地执行。三级判定：plausible / questionable / implausible。

检查项：
- **profiles**: 垂直剖面合理性（温度递减率、湿度分布）
- **fluxes**: 通量方向正确性（感热向上、潜热正值）
- **turbulence**: TKE 量级合理性

### Level 3 — 交叉验证

将模拟输出与参考数据对比：

| 模式 | 说明 |
|------|------|
| `era5` | WRF vs ERA5（T2/u10/v10/风廓线） |
| `palm_vs_wrf` | PALM vs WRF（平均风廓线/位温） |
| `radar` | WRF vs 雷达观测（风廓线，FDDA 场景） |
| `custom` | 通过 execute_python 自定义分析 |

---

## 公共服务

### SshSkillClient

**文件**: `app/services/ssh_skill_client.py`

基于 Paramiko 的 SSH 长连接封装。替代旧版的 ssh-skill 子进程方案。

核心方法：
- `connect_with_alias("wrf-server")` — 使用 SSH config 别名连接
- `execute(command)` — 执行远程命令，返回 (exit_code, stdout, stderr)
- `upload_file(local_path, remote_path)` — 上传文件
- `download_file(remote_path, local_path)` — 下载文件
- `disconnect()` — 断开连接

特性：
- 连接断开自动重连（最多 2 次）
- 命令执行超时可配置
- 支持 sftp 文件传输

### NamelistRenderer

**文件**: `app/services/namelist_renderer.py`

namelist 模板渲染引擎。将结构化参数渲染为 WPS/WRF 的 Fortran namelist 格式。

---

## 函数调用链

典型的 WRF 任务中各函数的调用顺序：

```
用户输入
    │
    ▼
requirement.WrfRequirement()     ← 解析为需求契约
    │
    ▼
check_remote_env()               ← 检查远程环境
    │
    ▼
domain_geometry()                ← 计算嵌套域几何
    │
    ▼
validate_namelist()              ← 验证 namelist 配置
    │
    ▼
provider_wrf(mode="real")        ← 执行 WPS + WRF
    │
    ▼
extract_metrics()                ← 提取指标
    │
    ▼
guard_check()                    ← 护栏检查
    │
    ▼
requirement.check_metrics()      ← 对照需求契约验证
    │
    ├── 通过 → 完成
    └── 失败 → error_analyzer() → apply_decision() → 重跑
```
