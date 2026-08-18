# WPS／WRF 参数分类

生成前必须为关键参数确定来源，并确认它是单值还是每个 domain 一个值。官方参数表中的 `single entry` 只能写一个值；`max_dom` 参数按 domain 顺序书写，不能因为模板有多列就机械复制。

## WPS 参数

| 分组 | 关键参数 | 确定依据与约束 |
| --- | --- | --- |
| `share` | `start_date`、`end_date`、`interval_seconds`、`max_dom` | 时间来自用户目标与 spin-up；输入气象文件必须覆盖全过程；间隔必须等于真实强迫数据频率。需要 nudging 或时变 SST 时，相关子域通常也需要完整时段。 |
| `geogrid` | `parent_id`、`parent_grid_ratio`、`i_parent_start`、`j_parent_start`、`e_we`、`e_sn` | 来自 domain 设计；嵌套关系必须与 WRF 一致。 |
| `geogrid` | `dx`、`dy`、`map_proj`、`ref_lat`、`ref_lon`、`stand_lon`、`truelat*` | WPS 中只指定 d01 的 `dx`、`dy`；投影由纬度和区域范围决定。 |
| `geogrid` | `geog_data_res`、`geog_data_path` | 分辨率标签必须存在于当前静态地理数据；路径来自目标环境，并优先使用绝对路径。 |
| `ungrib` | `out_format`、`prefix` | 与实际 Vtable、GRIB 数据及后续 metgrid 输入一致。 |
| `metgrid` | `fg_name`、`io_form_metgrid` | 多数据源时 `fg_name` 顺序会影响优先级；不得在未核对数据内容时随意调整。 |

## WRF 参数

| 分组 | 关键参数 | 确定依据与约束 |
| --- | --- | --- |
| `time_control` | `run_*`、`start_*`、`end_*`、`interval_seconds` | `run_*` 是单值；`real.exe` 依赖起止时间，`wrf.exe` 的运行时长可由 `run_*` 控制；`interval_seconds` 必须匹配 `met_em` 时间间隔。 |
| `time_control` | `history_interval`、`frames_per_outfile`、restart、I/O 格式 | 按用户产物和存储要求设置；长时或高分辨率运行应考虑 restart。常规 NetCDF I/O 使用目标版本验证过的设置。 |
| `domains` | `max_dom`、`e_we`、`e_sn`、嵌套参数、`dx`、`dy` | 与 WPS 一致。官方最佳实践只要求写 d01 的 `dx`、`dy`，子域由嵌套比推导。 |
| `domains` | `e_vert`、`p_top_requested`、`num_metgrid_levels`、土壤层数 | 垂直层数各域一致；`num_metgrid_levels` 和土壤层数必须从实际 `met_em` 数据读取，禁止猜测。 |
| `domains` | `time_step`、`parent_time_step_ratio` | 以 d01 网格距和稳定性估计；父子时间步比通常与网格比一致。 |
| `physics` | 微物理、积云、辐射、PBL、近地面、陆面、城市 | 由研究目标、分辨率、天气过程和目标版本共同决定，必须作为兼容组合选择。 |
| `physics` | `num_land_cat`、`radt`、`bldt`、`cudt` | `num_land_cat` 来自 geogrid 输出；调用间隔按分辨率和官方建议设置。 |
| `fdda` | grid nudging／obs nudging、时窗、系数、domain 开关 | 仅在任务要求且输入产物已准备时启用；读取 FDDA 专项说明。 |
| `dynamics` | `hybrid_opt`、阻尼、扩散和平流 | 使用目标版本默认值或成功基线；无明确依据时不为“更稳定”随意叠加选项。 |
| `bdy_control` | 边界控制和 nested 设置 | 由真实数据模式、domain 数量和目标版本决定。 |

用户未指定物理参数，不代表参数可以随意填写。LLM 应选择兼容方案并记录依据；影响用户目标且没有可靠依据的值，应先查证或向用户说明。

## 垂直层参数边界

- `num_metgrid_levels` 表示 `met_em` 输入气象场提供的垂直层数，必须与当前 `met_em` 的真实维度一致。
- `e_vert` 表示 WRF 模式自身的 eta 垂直层数，由目标顶压、近地层加密和垂直分辨率设计决定。
- 两者属于不同坐标和不同阶段，不存在 `e_vert <= num_metgrid_levels` 的约束；合法配置中 `e_vert` 可以大于 `num_metgrid_levels`。
- 发现 `num_metgrid_levels` 与 `met_em` 不一致时，只修正前者。不得仅为匹配输入层数而降低 `e_vert`，也不得把 `e_vert` 的值复制给 `num_metgrid_levels`。
