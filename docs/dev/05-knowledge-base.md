# 知识库

## 概述

知识库是 WPAgent 的领域知识存储。与大脑层的"怎么做"不同，知识库回答"为什么"——提供 WRF/PALM 模拟的气象学原理、参数含义、约束规则、错误诊断路径和历史经验。

设计目标：**AI 在决策前先查知识库，不凭训练数据猜测**。每次解决新问题后自动写入经验。

知识库是纯 Markdown 文件，无需向量数据库，减少运维复杂度。

---

## 目录结构

```
knowledge/
├── physics/             物理方案手册
│   ├── bl_pbl_physics.md      边界层方案（YSU/MYJ/ACM2 等）
│   ├── mp_physics.md          微物理方案（WSM6/Lin/Thompson 等）
│   ├── sf_surface_physics.md  陆面方案（Noah/Noah-MP 等）
│   └── scheme_combinations.md 方案组合建议
│
├── namelist/            参数参考
│   ├── domains.md             域与嵌套参数
│   ├── io_form.md             IO 格式参数
│   └── physics_params.md      物理参数说明
│
├── palm/                PALM 知识
│   ├── grid_and_runtime.md    网格与运行时参数
│   ├── land_surface.md        陆面参数
│   ├── palmpy_config.md       PALMPY 配置说明
│   └── radiation_microphysics.md 辐射与微物理
│
├── constraints/         WRF 约束规则
│   ├── io.md                  IO 格式约束
│   ├── nesting.md             嵌套比例约束
│   ├── phys_pairs.md          物理方案兼容性
│   └── stability.md           数值稳///定性约束
│
├── troubleshooting/     错误诊断树
│   └── common_issues.md       常见错误排查路径
│
├── data/                数据知识
│   └── vtable_mapping.md      VTable 映射说明
│
└── experience/          历史经验库（运行时自动积累）
    ├── 20260605_geogrid_报错_...   geogrid 读取文件报错
    ├── 20260605_real_模式失败_...   real.exe 失败
    ├── 20260606_WRF_wrfout_输出格式_...  wrfout 输出格式
    ├── 20260607_临时修正namelist_...    namelist 格式修复
    └── ...                          更多运行经验
```

此外，新增运行时生成的结构化数据：

---

## 各模块说明

### physics/ — 物理方案手册

每个物理方案独立成文，包含气象学含义和适用场景：

- **边界层方案** (`bl_pbl_physics.md`) — YSU（对流边界层）、MYJ（稳定边界层）、ACM2（非局地混合）等各自的特点和适用条件
- **微物理方案** (`mp_physics.md`) — WSM6、Lin、Thompson、Morrison 等方案的水相过程和计算开销
- **陆面方案** (`sf_surface_physics.md`) — Noah LSM（默认）、Noah-MP（植被交互）等
- **方案组合** (`scheme_combinations.md`) — 推荐搭配，如 YSU + Noah 适用于边界层研究

### namelist/ — 参数参考

对 namelist.input 关键参数的中文解释：

- **域参数** (`domains.md`) — `max_dom`、`dx`/`dy`、`e_we`/`e_sn`、`parent_grid_ratio`、`i_parent_start`/`j_parent_start`
- **IO 格式** (`io_form.md`) — `io_form_input`/`output`/`history` 的取值含义
- **物理参数** (`physics_params.md`) — `mp_physics`、`ra_lw_physics`、`bl_pbl_physics` 等参数选项

### palm/ — PALM 知识

PALM 大涡模拟的专用知识：

- **网格与运行时** (`grid_and_runtime.md`) — 网格尺寸、时间步长、并行设置
- **陆面参数** (`land_surface.md`) — 地表类型、植被参数、土壤参数
- **PALMPY 配置** (`palmpy_config.md`) — PALMPY 的 GIS 预处理配置说明
- **辐射与微物理** (`radiation_microphysics.md`) — PALM 辐射和微物理选项

### constraints/ — WRF 约束规则

硬约束和安全规则，护栏检查的知识依据：

- **IO 约束** (`io.md`) — 所有 IO 格式必须为 1（netCDF 经典格式），HDF5 版本不匹配会导致文件不可读
- **嵌套约束** (`nesting.md`) — 嵌套比例必须为 3 或 5 的整数倍、子域必须在父域范围内
- **方案兼容性** (`phys_pairs.md`) — 哪些物理方案可以 / 不可以组合使用
- **稳定性约束** (`stability.md`) — 时间步长与网格尺寸的比例要求、CFL 条件

### troubleshooting/ — 错误诊断树

常见 WRF 错误的排查路径和修复方法：

- WRF 崩溃后的逐级排查步骤
- rsl.error.0000 日志关键段落的含义
- d04 损坏、CFL 爆炸、NaN、文件锁等典型问题的诊断流程

### experience/ — 历史经验库

运行时自动积累的经验记录。每次 AI 解决新问题后，通过 `write_experience` 工具写入此目录。

V0.2.0 起 `write_experience` 写入 Markdown 的同时也会创建结构化候选（含 `conditions`、`recommended_params`、`evidence`），供后续回归评测后发布为 Skill。原始 Markdown 经验仍可用于知识检索，但科学参数的自动补全只读取已发布 Skill。

### user/ — 用户导入知识

通过 `user_add_knowledge` 工具或 `/api/knowledge/ingest` API 导入的外部知识，按分类存储在 `knowledge/user/{category}/` 下。

支持来源：URL 网页、原始文本、PDF、DOCX、PPTX、XLSX 文件。内容经 `classify_content()` 关键词评分自动分类（namelist / physics / palm / troubleshooting / constraints / data / experience / uncategorized）后，格式化为 YAML front-matter Markdown，后续可通过知识库工具检索。

文件命名规范：`YYYYMMDD_主题_关键词.md`

### candidates/、skills/ — 受控进化知识

- `candidates/` 保存由成功 Trace 或人工经验生成的候选，不直接生效。
- `skills/` 保存通过回归评测并人工发布的结构化 Skill。
- `skill_archive/` 保存历史版本，支持回滚。

原始 Markdown 经验只用于检索。科学参数的自动补全只读取已发布 Skill，详细流程见 [受控进化系统](10-evolution.md)。

---

## 知识库访问

AI 大脑通过三个工具访问知识库：

| 工具 | 功能 |
|------|------|
| `query_knowledge` | 查询指定知识文件内容 |
| `search_knowledge` | 按关键词搜索知识文件 |
| `write_experience` | 写入历史经验，并创建待评测候选 |
| `list_evolution_candidates` | 查看候选经验 |
| `list_skills` | 查看已发布 Skill |
| `match_skills` | 按任务条件匹配 Skill |
| `evaluate_evolution_candidate` | 运行候选回归评测 |

V0.2.0 新增 `user_add_knowledge`、`list_user_knowledge`、`delete_user_knowledge` 三个工具，支持从外部来源自动导入知识。

手册和历史经验仍以 Markdown 为主；进化候选和 Skill 使用结构化 JSON，以支持评测、版本管理和参数溯源。

---

## 维护指南

- **新增知识**: 在对应目录下创建 Markdown 文件，保持统一的标题层级
- **约束规则**: 更新时必须同步更新 `guard_check.py` 中的硬约束逻辑
- **经验积累**: 每次 trial 结束后，如果发现新的知识，通过工具写入 `experience/`
