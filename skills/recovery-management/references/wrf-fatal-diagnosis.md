# WRF FATAL 诊断

本文件用于 WRF `rsl.error.0000` 中出现 FATAL 或明确错误文本时的第一轮诊断。目标是先确认错误语义，再决定是否修改配置或运行环境。

## 强制顺序

1. 读取最近失败 SoftwareRun 返回的 `log_paths` 和 `stdout_tail`，定位实际失败的 `wrf_run_dir`。
2. 调用 `diagnose_rsl_log(run_dir=..., remote=true)`，优先使用其 `missing_runtime_files`、`failure_type` 和 evidence。
3. 如果错误文本包含 `does not exist`、`Cannot open file` 或 `No such file or directory`，先判断是不是运行目录缺文件；不得先修改 `ra_lw_physics`、`ra_sw_physics`、`icloud`、`time_step`。
4. 涉及 namelist 参数时，查 `Registry.EM_COMMON`、官方 namelist variables 或目标版本官方模板；不要用 best practice 示例页判断参数是否存在。
5. 涉及源码语义时，优先在远程 WRF 源码中搜索错误字符串，确认它是在查文件、查变量、查 namelist 还是查输入数据。

## 运行目录缺依赖

以下错误默认先归为运行目录依赖问题：

- `CLWRF: 'CAMtr_volume_mixing_ratio' does not exist`
- `Cannot open file 'namelist.input'`
- `No such file or directory`
- 日志明确给出某个 `.TBL`、`*_DATA`、`.formatted`、`.bin`、`.asc`、`.DBL` 文件缺失。

处理规则：

1. 检查本次 `runs/{software_run_id}/wrf` 是否存在精确文件名。
2. 检查 `WRF/run` 是否有同名或可链接的参考文件。
3. 如果是条件依赖，检查触发条件。例如 `ghg_input=1` 会要求 `CAMtr_volume_mixing_ratio`；普通短时天气模拟可回到 `wrf-namelist-generation` 显式设置 `ghg_input=0`。
4. 只有确认不是缺运行目录依赖后，才考虑物理方案或数值稳定性。

## 禁止的诊断捷径

- 不要把“文件不存在”解释为 `wrfinput` 变量不存在，除非源码或 NetCDF 检查证明它确实在读取 NetCDF 变量。
- 不要因为 best practice 页面没有某个参数，就判断该参数不存在；必须查完整参数表或 Registry。
- 不要添加没有来源的 namelist 参数，例如为了修复 `CAMtr_volume_mixing_ratio` 而加入 `cam_abs_dim1`、`cam_abs_dim2`。
- 不要在同一错误重复出现后继续随机修改 namelist 并重跑。

## 输出要求

诊断结论必须包含：

- 失败阶段：`real`、`wrf` 或其它阶段。
- 关键错误行。
- 错误类型：缺运行文件、namelist 参数、输入数据、数值稳定性、MPI／资源或未知。
- 证据来源：rsl、namelist、Registry、源码、官方文档或运行目录检查。
- 下一步：回到哪个 Skill，或是否需要用户确认。
