# PALM 流程现状与目标流程差异分析

本文记录 WPAgent 当前 PALM 流程与预期效果之间的差异，用于后续逐步修改 Skill、Tool 和生命周期闭环。本文只描述流程问题和改造方向，不记录单次实验的详细日志。

## 目标

PALM 相关流程应像 WRF 流程一样，先完成任务规划和输入门控，再进入配置生成、软件执行、输出验证和报告闭环。PALM 域契约不是第一步，而是任务规划结果中的一个关键组成部分，并应贯穿 static driver、dynamic driver、namelist、执行和验证。

## 官方依据

后续 PALM 相关 Skill 和 Tool 的规则应优先依据以下来源：

- PALM 官方文档入口：[PALM 25.10.1](https://docs.palm-model.com/25.10.1/)
- PALM static driver：[Static Driver](https://docs.palm-model.com/25.10.1/Reference/LES_Model/IO-Files/Drivers/static/)
- PALM dynamic driver：[Dynamic Driver](https://docs.palm-model.com/25.10.1/Reference/LES_Model/IO-Files/Drivers/dynamic/)
- PALM namelist：[Namelists](https://docs.palm-model.com/25.10.1/Reference/LES_Model/Namelists/)
- PALM mesoscale nesting：[Mesoscale Nesting](https://docs.palm-model.com/25.10.1/Guide/LES_Model/Modules/Mesoscale_nesting/)
- PALMPY 仓库：[stefanfluck/palmpy](https://github.com/stefanfluck/palmpy)
- WRF4PALM 仓库：[dongqi-DQ/WRF4PALM](https://github.com/dongqi-DQ/WRF4PALM)
- WRF4PALM 论文：[WRF4PALM v1.0](https://gmd.copernicus.org/articles/14/2503/2021/)

需要注意：PALM 官方 static driver 约定中，水平维度通常对应 `nx+1` 和 `ny+1`；WRF4PALM 配置中的 `nx/ny` 语义与 PALM namelist 的最大索引语义容易混淆，必须由 WPAgent 工具或提示词显式转换。

## 预期主流程

```text
1. simulation-planning
   明确用户目标、运行类型、输入来源、模拟时段、成功标准和后续步骤。

2. data-preparation
   准备或确认 WRF 输出、DEM、土地利用、建筑数据等输入。

3. palm-driver-generation
   根据规划选择 static driver、dynamic driver 或二者同时生成。

4. palmpy-workflow
   生成并验收 static driver，得到地形、地表、建筑和 origin_z。

5. wrf4palm-workflow
   使用同一 PALM 域契约和 static driver 的 origin_z 生成 dynamic driver。

6. palm-namelist-generation
   根据已验收的 static/dynamic driver 生成 PALM namelist。

7. palm-namelist-validation
   联合校验 namelist、static driver 和 dynamic driver。

8. palm-execution
   先执行 smoke test，再执行正式模拟。

9. palm-output-collection / palm-output-validation / visualization-and-reporting / simulation-optimization
   收集、验证、报告和必要的优化。
```

## 当前流程与预期流程对比

| 阶段 | 预期效果 | 当前表现 | 缺口 | 修改方向 |
|---|---|---|---|---|
| 任务规划 | 先判断 PALM-only、WRF→PALM、复用已有 WRF、smoke test 或正式模拟 | 当前容易直接进入 PALMPY、WRF4PALM 或 recovery | 缺少 PALM 总流程规划 | 强化 `simulation-planning` 中 PALM 场景规划 |
| 输入数据准备 | 在运行前确认 WRF 输出、DEM、土地利用、建筑数据齐全且满足时间和空间需求 | 很多问题到 PALMPY 或 PALM 运行阶段才暴露 | 数据门控不足 | 强化 `data-preparation` 对 PALM 输入的检查 |
| PALM 域契约 | 规划阶段形成中心点、投影、分辨率、网格、时间、输出间隔等统一契约 | 契约分散在 PALMPY、WRF4PALM 和 namelist 中 | static、dynamic、namelist 容易各自理解 | 在 driver 阶段显式继承同一个 PALM 域契约 |
| static driver | 先生成并验收地形、土地利用、建筑等 static driver | 当前可能先跑 WRF4PALM，再发现 PALMPY 失败 | static/dynamic 先后关系不稳定 | WRF→PALM 场景优先完成 PALMPY static driver |
| dynamic driver | WRF4PALM 使用已确定的 PALM 域和 `origin_z` | static driver 未闭环时可能使用临时高度基准 | `origin_z` 来源不稳 | WRF4PALM 必须读取 static driver 或明确临时依据 |
| namelist 生成 | 只基于已验收 driver 生成 namelist | 可能在 driver 未完全可靠时进入配置生成 | driver 与 namelist 的绑定不够强 | 强化 `palm-namelist-generation` 的 driver 前置条件 |
| 联合校验 | 校验 namelist、static driver、dynamic driver 三者一致 | `validate_palm_config` 更多是配置文件校验，最终联合校验在运行工具里补做 | 校验时机偏晚 | 增强前置联合校验提示词和工具验收逻辑 |
| smoke test | 新区域或新 driver 先跑 5 分钟 smoke test | 已有提示词，但依赖前面 driver 稳定性 | 门控还不够前置 | `palm-execution` 保持强制 smoke test，避免直接长时运行 |
| 恢复处理 | 区分输入问题、配置问题、软件环境问题、第三方软件 bug | 当前容易让 LLM 直接要求修改 PALMPY 源码 | 恢复分层不足 | `recovery-management` 增加 PALM/PALMPY 失败分层 |
| 产物闭环 | static driver、dynamic driver、namelist、日志、输出都登记 Artifact | 大部分已有，但仍依赖路径追踪和旧产物判断 | Artifact 契约不够清晰 | 在各 Skill 中明确每阶段必须产生和验收的 Artifact |

## 这次 PALM 调试暴露的问题

### 1. WRF4PALM 早于 PALMPY 闭环

当前运行中，WRF4PALM 已生成 dynamic driver，但 PALMPY static driver 随后失败。这说明流程允许 dynamic driver 在 static driver 未完全闭环时先完成。对复杂地形和真实建筑数据场景，这不够稳，因为 dynamic driver 应继承 static driver 的 PALM 域契约和 `origin_z`。

### 2. static driver 输入契约不明确

DEM 和土地利用最终为 `101×101`，建筑栅格为 `100×100`。这不是建筑数据本身缺一格，而是 PALM 网格点数、网格单元数和 PALMPY 栅格化边界没有统一。

后续应明确：

```text
如果 PALM namelist 使用 nx/ny 作为最大索引，
则 static driver 的 x/y 维度应为 nx+1 / ny+1。
DEM、土地利用、建筑必须在 PALMPY 前对齐到同一目标尺寸。
```

### 3. PALMPY 环境检查不足

运行时连续暴露 `geopandas` 和 `osgeo` 缺失，说明环境检查没有覆盖 PALMPY 的真实 Python 依赖。后续 `check_palm_env(scope="palmpy")` 应检查至少：

- PALMPY 入口脚本是否存在
- PALMPY 使用的 Python 解释器
- `geopandas`
- `osgeo.gdal`
- `rasterio`
- `netCDF4`
- `xarray`
- `pyproj`
- `shapely`

### 4. 恢复策略容易进入第三方源码修改

修改远程 PALMPY `make_static.py` 可以作为临时实验补丁，但不应成为默认主路径。优先级应是：

```text
先检查输入数据契约
再检查配置契约
再检查运行环境
最后才判断第三方软件 bug
```

## 推荐修改顺序

### 第一阶段：只改提示词

1. 修改 `simulation-planning`，加入 PALM 场景规划规则。
2. 修改 `data-preparation`，加入 PALM 输入数据门控。
3. 修改 `palm-driver-generation`，明确 static/dynamic 的顺序和共同契约。
4. 修改 `palmpy-workflow`，明确 GIS 输入必须在运行前满足同投影、同范围、同分辨率、同目标尺寸。
5. 修改 `wrf4palm-workflow`，明确优先继承 static driver 的契约和 `origin_z`。

### 第二阶段：小幅增强工具

1. 增强 `check_palm_env(scope="palmpy")`，检查 PALMPY Python 依赖。
2. 增强 `validate_palm_config` 或新增内部校验逻辑，使其能检查 PALMPY 输入尺寸契约。
3. 在 `run_palmpy` 前增加 static input contract check，提前发现 `100×100 / 101×101` 类问题。

### 第三阶段：闭环增强

1. 明确 static driver、dynamic driver、palm namelist 的联合验收规则。
2. 明确每阶段成功后应该登记哪些 `Artifact`。
3. 将 PALM smoke test 的成功标准和正式运行交接写清楚。
4. 将 PALM 失败后的恢复分层写入 `recovery-management`。

## 涉及文件

优先修改提示词：

- `code/V4/skills/simulation-planning/SKILL.md`
- `code/V4/skills/simulation-planning/references/plan-creation.md`
- `code/V4/skills/data-preparation/SKILL.md`
- `code/V4/skills/palm-driver-generation/SKILL.md`
- `code/V4/skills/palmpy-workflow/SKILL.md`
- `code/V4/skills/palmpy-workflow/references/static-driver-workflow.md`
- `code/V4/skills/wrf4palm-workflow/SKILL.md`
- `code/V4/skills/wrf4palm-workflow/references/dynamic-driver-workflow.md`
- `code/V4/skills/palm-namelist-generation/SKILL.md`
- `code/V4/skills/palm-namelist-validation/SKILL.md`
- `code/V4/skills/palm-execution/SKILL.md`
- `code/V4/skills/recovery-management/SKILL.md`

可能需要小幅修改代码：

- `code/V4/agent/tools/palm/tools.py`
- `code/V4/app/functions/provider_palm.py`
- `code/V4/app/functions/check_remote_env.py`

## 当前结论

当前 PALM 流程已经具备基本工具链，但流程稳定性还不足。主要问题不在单个工具，而在 PALM 任务缺少类似 WRF 的前置规划、输入门控和统一契约。后续应优先通过 Skill 提示词修正流程，再用少量工具校验做兜底。
