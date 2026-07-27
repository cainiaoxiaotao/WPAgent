# 20260726 PALM 成都 4 km 域 WRF4PALM/PALMPY 5 分钟 smoke test 成功经验

## 场景

- 项目：`proj_20260703_test`
- Conversation：`conv_20260723_231954_52b512`
- SimulationCase：`sim_20260725_104324_62990b`
- 目标：使用 WRF 输出、PALMPY static driver 和 WRF4PALM dynamic driver 启动 PALM。
- 区域：中心 `104.31E, 30.54N`，约 `4.05 km × 4.05 km`，`50 m` 水平网格。

## 已验证事实

1. 直接运行 3 小时 PALM 在调试阶段耗时过长，远程进程仍在运行时，本地同步式调用可能已超时并把 `SoftwareRun` 标记为 failed。
2. 改用短时 PALM smoke test 后，链路可跑通：
   - PALM namelist ConfigVersion：`cfg_20260726_121340_0c16f2`
   - PALM SoftwareRun：`swrun_20260726_121839_769743`
   - 输出 Artifact：`art_20260726_124024_7a65ba`
3. 本次 smoke test 使用 `end_time=600 s`、`dt_data_output=60 s`，实际生成 10 个输出时次。用户确认以后 smoke test 不需要 10 分钟，5 分钟即可。
4. 因此后续默认 smoke test 应采用 `end_time=300 s`、输出间隔 `60 s`，理论上应得到约 5 个输出时次。
5. 输出收集后本地目录包含 4 个 PALM NetCDF：
   - `*_3d.000.nc`
   - `*_av_3d.000.nc`
   - `*_pr.000.nc`
   - `*_ts.000.nc`

## 可复用流程经验

新的 PALM 区域、新的 static/dynamic driver 或刚修复过的 WRF4PALM/PALMPY 链路，不应直接进入正式长时段 PALM。推荐流程：

1. 基于正式配置创建独立 smoke test ConfigVersion。
2. 只缩短模拟时间和输出间隔，不改变网格、区域、static driver、dynamic driver 和主要物理开关。
3. 推荐设置：
   - `end_time = 300`
   - `dt_data_output = 60.0`
   - `dt_data_output_av = 60.0`
   - `dt_dots = 60.0`
   - `dt_dopr = 60.0`
4. smoke test 完成后必须调用 `collect_palm_outputs` 下载并登记本地 Artifact。
5. 验收 NetCDF 可读性和 `time` 维度；预期约 5 个输出时次。
6. smoke test 只证明运行链路可用，不能替代用户要求的正式模拟时长。

## 失败边界

- 远程 `OUTPUT` 目录在 PALM 运行过程中为空不一定是失败；PALM 常先写临时目录，结束后由 `palmrun` 归档。
- 本地 API 或工具调用超时不等同于 PALM 物理失败；需要用 `software_run_id` 检查远程进程和 `MONITORING/wpagent_palmrun.log`。
- smoke test 成功后如果用户需要正式 3 小时或更长时段，必须创建或激活正式长时段配置后重新运行。

## 置信度

`medium`。本经验来自一次完整链路验证，证据完整，但仍需要在其它区域和其它 PALM 配置上复现后才能升级为高置信规则。
