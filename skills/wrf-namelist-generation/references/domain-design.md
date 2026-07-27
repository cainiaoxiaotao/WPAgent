# Domain 设计

## 设计目标

domain 必须真实覆盖用户指定的目标区域，同时给侧边界、地形过渡和尺度相互作用留出缓冲。最内层不能只在几何上接近目标点，而必须满足用户对空间覆盖和有效网格数的要求。

## LLM 设计与脚本计算步骤

1. 从用户需求确定最内层的目标分辨率、中心位置、最小覆盖范围和期望网格数。
2. 选择嵌套层数与 `parent_grid_ratio`。d01 必须为 1，子域优先使用 3∶1 或 5∶1；偶数嵌套比通常不推荐，除非已有验证依据。
3. 分别确定每层 `dx`、`dy`、`e_we` 和 `e_sn`。不要把最内层网格数按嵌套比逐层乘回 d01；那会把一个 30 km 的目标区错误放大成大陆或半球尺度。外层 domain 应按天气系统、边界缓冲和计算成本独立设计，内层 domain 应按用户目标区设计。
4. 官方最佳实践建议 domain 通常不少于约 100×100 个网格点。用户提出更小网格时，应说明边界影响风险并给出调整方案，不能静默改变用户要求。
5. 根据纬度和区域跨度选投影：中纬度优先 Lambert、低纬度可用 Mercator、高纬度可用 Polar、全球范围用经纬投影。所有 domain 使用同一投影。
6. `ref_lat`、`ref_lon` 通常放在 d01 中心附近，`stand_lon` 通常与 `ref_lon` 一致；最终应在 geogrid 后检查 map factor 是否合理。
7. d01 的 `i_parent_start`、`j_parent_start` 为 1。子域必须完全位于父域内，并与父域边界保留足够缓冲；子域的 `i_parent_start`、`j_parent_start` 不能为 1，不能贴着父域西南角，也不能靠近东、北边界。若所有子域都和父域同中心，应根据父域和子域尺寸计算起点，不能把所有子域起点写成 1。
8. 根据 d01 分辨率、地形、垂直层数和物理过程选择 `time_step`。`6 × d01 网格尺度（km）` 只是初始上限；复杂地形、较大 map factor 或 CFL 风险下应降到约 4 倍或 3 倍，并使时间步合理整除输出间隔。
9. `parent_time_step_ratio` 通常与 `parent_grid_ratio` 一致。确保 WPS 与 WRF 中的域数、网格数、嵌套关系和时间信息一致。
10. 将选定的尺寸、嵌套比和目标中心写入一段 Python 代码，调用 `execute_python` 计算起点、边距和约束检查。不得由 LLM 直接心算后保存。

## 强制计算契约

对同中心嵌套，子域在父域中的连续起点为：

```text
start = (parent_n + 1) / 2 - (child_n - 1) / (2 * ratio)
```

起点必须是有效整数。若连续起点不是整数，Python 应比较相邻整数候选，在保证子域完全位于父域内的前提下，选择中心残差最小的候选，而不是随意取整。每个方向都必须检查：

```text
(child_n - 1) % ratio == 0
west_or_south_margin = start - 1
east_or_north_margin = (parent_n - 1) - margin - (child_n - 1) / ratio
```

所有边距必须为非负，并满足本次设计声明的最小缓冲。非同中心嵌套必须根据目标经纬度和当前投影编写投影感知的 Python 计算；资料不足时不得用经纬度差直接当网格索引。

`execute_python` 最后必须打印一个 JSON 对象，至少包含：

```json
{
  "e_we": [82, 64, 58, 46],
  "e_sn": [82, 64, 58, 46],
  "parent_id": [1, 1, 2, 3],
  "parent_grid_ratio": [1, 3, 3, 3],
  "i_parent_start": [1, 31, 23, 22],
  "j_parent_start": [1, 31, 23, 22],
  "margins": [],
  "checks_passed": true,
  "diagnostics": []
}
```

示例数值只说明输出结构，不能替代本次计算。LLM 必须确认 JSON 中的数组长度等于 `max_dom`、`checks_passed` 为 `true` 且 `diagnostics` 没有 error，才能把结果写入 `namelist.wps`。脚本不得直接编辑配置文件。

## 禁止的 domain 设计错误

- 不要使用 `d04 e_we=31 → d03=91 → d02=271 → d01=811` 这类反向乘法。`e_we/e_sn` 不是“所有子域完整铺满父域”的递推结果。
- 不要把 `i_parent_start/j_parent_start` 全部设为 1。除 d01 外，任何子域起点为 1 都表示子域贴近父域边界，通常应视为错误。
- 不要生成跨度明显失控的 d01。城市或区域嵌套模拟中，若 d01 达到数千公里以上，必须重新设计；成都 27-9-3-1 km 四层嵌套通常不应出现一万公里级外层。
- 不要为了满足“最内层约 30×30”而让外层网格数急剧膨胀。用户给出的 30×30 是目标细网格近似值，若科学上太小，应解释风险并建议扩大 d04，而不是扩大 d01 到荒唐范围。

## 建议的思考顺序

1. 先确定 d01 需要覆盖的天气背景范围，例如区域边界和上游缓冲。
2. 再确定 d02/d03 逐步聚焦目标城市或地形区域。
3. 最后确定 d04 是否满足用户目标区、雷达站点和 1 km 分辨率需求。
4. 对每个子域，用父域坐标计算 `i_parent_start/j_parent_start`，让子域位于父域内部并留出边界缓冲。
5. 保存前核对 `SimulationCase.metadata.domain_requirement`。它定义了目标 domain、中心或覆盖语义以及容差；不得把 `ref_lat/ref_lon` 等同于所有嵌套域的实际中心。

## WPS 写法

`namelist.wps` 的 `dx`、`dy` 只写 d01 网格距，子域网格距由 `parent_grid_ratio` 推导。Lambert、Mercator 和 Polar 投影通常保持 `dx = dy`。

## 校验反馈后的修复边界

程序化校验仍由 `wrf-namelist-validation` 执行。校验失败后，先固定未报错字段，再把校验器返回的当前值、建议值和目标中心重新送入 `execute_python` 验算。若错误仅属于 `i_parent_start/j_parent_start`，不得同时改变 `e_we/e_sn`、`dx/dy`、投影或嵌套比。只有校验明确证明当前尺寸无法满足覆盖范围或缓冲要求，才能开始新的尺寸设计轮次。

在 `validate_namelist_config` 返回通过前，不得声称“子域已经居中”或“目标区域已经覆盖”。校验报告会给出实际中心、偏移距离、当前起点和共享目标中心时的建议起点；修复时必须新建 ConfigVersion，不能覆盖原版本。

若同一错误连续出现两次，或连续三个 rejected ConfigVersion 的目标域中心偏差没有减小，停止继续创建版本，加载 `recovery-management`。这时应报告固定参数、每轮计算 JSON、校验反馈和偏差变化，不再回退到早已失败的候选。
