# FDDA／Obs Nudging 配置

用户明确要求雷达融合、FDDA 或观测 nudging 时，不得生成普通非 FDDA namelist 代替。配置前必须确认 data-preparation 已为当前 SimulationCase 产生并登记覆盖目标时段的 `.obs` 产物。

## 必读资料

- [FDDA 四维数据同化参数](../../../knowledge/namelist/fdda.md)：`&fdda`、obs nudging、时窗、松弛系数和 `OBS_DOMAIN` 约束。
- [WRF 雷达 FDDA 跨阶段流程](../../simulation-planning/references/radar-fdda-workflow.md)：本地转换、远程 WPS／real.exe／wrf.exe 的顺序与成功判定。
- [雷达数据准备](../../data-preparation/references/radar-data.md)：CDWL 转换产物和当前案例产物约束。

## 可选历史案例

- [成都四层嵌套 FDDA 配置经验](../../../knowledge/experience/20260616_成都_4_层嵌套_WRF_模拟_CDWL_雷达_FDDA_-_关键配置经验.md)：可追溯的案例参考。
- [成都四层嵌套 FDDA 修复经验](../../../knowledge/experience/20260617_成都4层嵌套WRFCDWL雷达FDDA_-_关键配置与修复经验.md)：格式、高度基准和参数类型问题。

历史案例不是必读资料。只有当前问题与其错误类型直接相关时才读取，并且只能
用于识别错误机制，不能提供当前案例的 domain 数量、目标站点、时段、系数、
影响半径或文件路径。当前配置必须由当前 `SimulationCase`、当前观测 Artifact
和当前 WRF 构建重新确定。

## 生成约束

- 根据观测覆盖时段设置 FDDA 开始、结束和输入间隔，不得把超出观测范围的时段冒充为已同化。
- `fdda_start`、`fdda_end` 的单位是分钟。3 小时全时段同化应写
  `fdda_end=180`，不能写成 `3` 或 `10800`。
- 明确哪些 domain 启用 obs nudging，并保持相关列表长度与 `max_dom` 一致。
- `obs_twindo` 是以小时为单位的半窗口。30 分钟写为 `0.5`；不得把
  分钟数 `30.0` 直接写入 namelist。
- `obs_nudge_opt`、`fdda_start`、`fdda_end`、`obs_nudge_wind`、
  `obs_coef_wind`、`obs_nudge_temp`、`obs_nudge_mois`、`obs_rinxy`、
  `obs_twindo` 和 `obs_ionf` 都按 `max_dom` 显式展开，不依赖嵌套域回退。
- `max_obs`、`obs_rinsig`、`obs_npfi`、`obs_idynin`、`obs_dtramp`、
  `obs_prt_max` 和 `obs_ipf_*` 是单值，不得按 `max_dom` 展开。
- `max_obs` 必须依据实际观测量设置。常规起点可参考官方示例
  `150000`，不得无依据缩小到 `150`。
- `auxinput11_end_h` 的单位是小时，不能直接复制以分钟表示的
  `fdda_end`。只有 `auxinput11_interval_s` 以秒为单位；若使用
  `auxinput11_interval`，不得把 `1800` 秒直接写成该参数的值。
- `auxinput11_interval`、`auxinput11_interval_s` 和
  `auxinput11_end_h` 在标准目标 Registry 中都是整数数组。
  例如 4 分钟输入间隔应写 `auxinput11_interval=4`，240 秒输入间隔应写
  `auxinput11_interval_s=240`，3 小时结束时刻应写
  `auxinput11_end_h=3`；不得写成 `4.0`、`240.0` 或 `3.0`。
- 根据观测类型和研究目标设置风、温度和水汽 nudging；CDWL 风廓线数据不能凭空扩展为未观测变量。
- 启用 `obs_nudge_temp` 或 `obs_nudge_mois` 时，必须同步提供正值
  `obs_coef_temp` 或 `obs_coef_mois`；关闭时不得伪造同化效果。
- `obs_idynin` 和 `obs_dtramp` 只用于同化提前结束时的动态初始化退坡，
  不能作为所有 FDDA 任务的固定默认组合。
- WPS 之前只有 `.obs` 而尚无 `OBS_DOMAIN*` 可以是正常中间状态。不得因此关闭 FDDA，也不得声称同化已完成。
- 官方 obs FDDA 流程按 domain 使用 `OBS_DOMAIN101`、`OBS_DOMAIN201` 等文件名；这些文件必须与常规 WRF 输入一起出现在运行目录中。
- 上层观测 nudging 依赖有效气压。仅有高度的风廓线数据需要可靠地估算或补充气压；不准确的气压会直接影响同化。
- `obs_nudge_opt` 是每个 domain 分别设置的参数。启用域、观测覆盖和 `max_dom` 必须一致。
- 首次运行可使用目标版本支持的 `obs_ipf_errob`、`obs_ipf_nudob`、`obs_ipf_in4dob` 等诊断开关确认观测读取和 nudging 是否真正发生，不能只根据 namelist 中存在 `&fdda` 判定成功。
- 对参数名、标量／数组形式和 WRF 版本兼容性不确定时，必须按 [资料查找与 Web 补偿](source-retrieval.md) 查询目标版本的 `README.obs_fdda`、参数表或 Registry。
- 证据优先级为：远程目标构建的 Registry／README 和实际解析结果，
  其次是同版本官方模板，再其次是本知识库；历史经验不能覆盖目标构建事实。
- `real.exe` 输出 `ERROR while reading namelist` 和 `Maybe here?` 时，
  `Maybe here?` 只是解析器给出的附近位置，不等于该参数不受支持。必须先检查
  目标 Registry 中的参数类型、数组维度和单位。若 Registry 明确存在该参数，
  优先修正字面类型或格式，不得通过删除 FDDA 必需控制项绕过错误。

雷达 CSV 到 `.obs` 的转换必须在本地数据准备环境执行，不得把转换脚本上传到远程服务器临时运行。配置生成只引用已登记的观测 Artifact。
