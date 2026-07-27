# WRF 优化

本文件只用于主对象为 `WRF` 的优化。不要把 PALM static driver、dynamic driver 或 LES 参数当作 WRF 参数修改。

## WRF 优化对象

WRF 优化主要面向中尺度背景场和同化效果：

- domain 与嵌套：中心、范围、分辨率、嵌套比例、parent start、垂直层。
- 时间设置：spin-up、模拟时段、输出频率、时间步长。
- 物理方案：PBL、近地面层、陆面、微物理、长短波辐射、积云参数化。
- 同化设置：FDDA、OBS nudging、grid nudging、观测窗口、影响半径、权重和 ramp。
- 初始场和边界场：ERA5、GFS 或其它 forcing 的覆盖、层数、时间间隔和变量完整性。
- 下垫面与静态数据：地形、土地利用、城市参数、地表类型。

## 常见评价目标

- `predictive_skill`：与独立站点、雷达留出样本、ERA5 或其它参考数据比较。
- `assimilation_fit`：评价同化观测拟合，但不能直接宣称独立预报能力提高。
- `process_diagnosis`：边界层高度、温湿风廓线、低空急流、城市热岛或降水过程。
- `engineering_constraint`：能稳定完成 WPS、real.exe、wrf.exe 并生成目标时空范围输出。

若用户要求融合 CDWL 雷达，FDDA 或 OBS nudging 是默认优先路径；若无法融合，必须说明阻塞原因，不得偷懒改成无同化运行。

## 参数调整原则

- 先确认当前 namelist 参数是否真实被 WRF 版本支持。若参数不在知识库、官方资料或当前 WRF 可执行环境中确认，不要加入。
- 不要一次改多个无关物理方案。优先 OFAT，除非物理机制要求联动。
- 同化参数变化要同时检查拟合指标和保护指标，避免只让同化观测变好而破坏背景场。
- domain、时间步长和垂直层调整必须重新验证 WPS／WRF 配置。
- 用户目标是目标时段时，可以增加 spin-up，但评价只在目标时段进行。

## WRF Candidate 需要加载的 Skill 链

按实际修改选择：

- 修改 WPS 或 domain：加载 `wrf-namelist-generation`、`wrf-namelist-validation`、`wrf-execution`、`wrf-output-validation`。
- 修改 WRF physics 或 FDDA：加载 `wrf-namelist-generation`、`wrf-namelist-validation`、`wrf-execution`、`wrf-output-validation`。
- 修改 forcing 或观测数据：加载 `data-preparation`，必要时加载 `simulation-planning` 中的 FDDA 流程参考。
- 执行失败或日志报错：加载 `recovery-management`，不要在本 Skill 内自行猜修。

## 可用优化策略

- 单 Candidate：适合明确问题，例如 d04 位置错误、FDDA 未生效、目标时段缺输出。
- 敏感性筛选：适合 PBL、近地面层、陆面、同化权重等多个候选因素不明确。
- 贝叶斯优化：适合参数空间已收窄，且每次运行成本可接受时，例如 nudging 权重、影响半径、PBL 参数组合的低成本筛选。
- 多目标优化：适合风场、温度、湿度、PBLH 或降水指标冲突时。

## 禁止事项

- 不因 WRF 输出能运行就认为优化完成。
- 不用同化数据拟合替代独立验证。
- 不把 PALM 结果差直接归因于 WRF，除非 WRF→PALM 链路证据支持。
- 不在没有依据时加入 namelist 参数。
- 不覆盖 Baseline ConfigVersion、SoftwareRun 或输出 Artifact。
