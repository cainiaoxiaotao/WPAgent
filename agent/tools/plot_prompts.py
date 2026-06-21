"""WRF/PALM 气象绘图提示词库。

每张图以自然语言段落描述，包含：
  1. 数据源（变量、维度、坐标）
  2. 绘图参数（投影、色卡、图幅）
  3. 样式细节（坐标轴、图例、标记）
  4. 跨源对比（有条件叠加 ERA5/PALM/Obs）
  5. 回退策略（无依赖时降级）

AI 收到提示词后用 execute_python 自行编写代码完成绘图。
"""

from __future__ import annotations

# ── 分类常量 ────────────────────────────────────────────────────────────

CAT_TERRAIN = "地形与网格设置图"
CAT_SPATIAL = "空间水平分布图"
CAT_PROFILE = "垂直剖面与层结曲线图"
CAT_TIMESERIES = "时间序列与演变图"
CAT_DIAGNOSTIC = "模型评估与统计诊断图"
CAT_ENERGY = "能量与通量图"
CAT_CLOUD = "降水与云微物理图"

CATEGORY_ORDER = [
    CAT_TERRAIN,
    CAT_SPATIAL,
    CAT_PROFILE,
    CAT_TIMESERIES,
    CAT_DIAGNOSTIC,
    CAT_ENERGY,
    CAT_CLOUD,
]

# ── 目录条目：每种图的元数据 ──────────────────────────────────────────
# 每项: (id, name, category, required_vars, has_3d, multitime)
# has_3d=True 表示需要 U/V/T/QVAPOR/PH 等 3D 变量
# multitime=True 表示需要多个时间步文件

PLOT_CATALOG: list[dict] = [
    # ── 一、地形与网格设置图 ──
    {"id": "terrain_map",         "name": "地形高程图",
     "cat": CAT_TERRAIN,          "vars": ["HGT_M", "XLAT", "XLONG"],
     "data": "geo_em",           "has_3d": False, "multi": False},
    {"id": "landuse_map",         "name": "土地利用/覆盖图",
     "cat": CAT_TERRAIN,          "vars": ["LU_INDEX", "XLAT", "XLONG"],
     "data": "geo_em",           "has_3d": False, "multi": False},
    {"id": "domain_nesting",      "name": "嵌套域配置图",
     "cat": CAT_TERRAIN,          "vars": [],
     "data": "geo_em",           "has_3d": False, "multi": False},
    {"id": "grid_resolution",     "name": "网格分辨率示意图",
     "cat": CAT_TERRAIN,          "vars": [],
     "data": "namelist",         "has_3d": False, "multi": False},
    {"id": "palm_static_fields",  "name": "PALM 静态输入场图",
     "cat": CAT_TERRAIN,          "vars": [],
     "data": "palm_input",       "has_3d": False, "multi": False},

    # ── 二、空间水平分布图 ──
    {"id": "t2_map",              "name": "2m 温度分布",
     "cat": CAT_SPATIAL,          "vars": ["T2", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "wind_map",            "name": "10m 风场图（风矢量+温度背景）",
     "cat": CAT_SPATIAL,          "vars": ["T2", "U10", "V10", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "wspd_map",            "name": "10m 风速标量分布",
     "cat": CAT_SPATIAL,          "vars": ["U10", "V10", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "psfc_map",            "name": "海平面气压场",
     "cat": CAT_SPATIAL,          "vars": ["PSFC", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "q2_map",              "name": "2m 比湿/相对湿度分布",
     "cat": CAT_SPATIAL,          "vars": ["Q2", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "precip_map",          "name": "累积降水分布",
     "cat": CAT_SPATIAL,          "vars": ["RAINC", "RAINNC", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "pblh_map",            "name": "边界层高度分布",
     "cat": CAT_SPATIAL,          "vars": ["PBLH", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "flux_map",            "name": "感热/潜热通量分布",
     "cat": CAT_SPATIAL,          "vars": ["HFX", "LH", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "radiation_map",       "name": "向下短波/长波辐射分布",
     "cat": CAT_SPATIAL,          "vars": ["SWDOWN", "GLW", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "pressure_850",        "name": "850hPa 等压面图",
     "cat": CAT_SPATIAL,          "vars": ["U", "V", "T", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "pressure_500",        "name": "500hPa 等压面图",
     "cat": CAT_SPATIAL,          "vars": ["U", "V", "T", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "pressure_200",        "name": "200hPa 等压面图（高空急流）",
     "cat": CAT_SPATIAL,          "vars": ["U", "V", "T", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "cape_map",            "name": "CAPE / CIN 分布",
     "cat": CAT_SPATIAL,          "vars": ["CAPE", "CIN", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},

    # ── 三、垂直剖面与层结曲线图 ──
    {"id": "wind_profile",        "name": "风速垂直廓线",
     "cat": CAT_PROFILE,          "vars": ["U", "V", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "temperature_profile", "name": "温度垂直廓线（含干绝热线）",
     "cat": CAT_PROFILE,          "vars": ["T", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "qvapor_profile",      "name": "比湿垂直廓线",
     "cat": CAT_PROFILE,          "vars": ["QVAPOR", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "theta_profile",       "name": "位温垂直廓线",
     "cat": CAT_PROFILE,          "vars": ["T", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "w_profile",           "name": "垂直速度廓线",
     "cat": CAT_PROFILE,          "vars": ["W", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "cross_section_lat",   "name": "沿经向垂直剖面",
     "cat": CAT_PROFILE,          "vars": ["U", "V", "T", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "cross_section_lon",   "name": "沿纬向垂直剖面",
     "cat": CAT_PROFILE,          "vars": ["U", "V", "T", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "cross_section_path",  "name": "沿任意路径垂直剖面",
     "cat": CAT_PROFILE,          "vars": ["U", "V", "T", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "skewt",               "name": "Skew-T / log-P 探空图",
     "cat": CAT_PROFILE,          "vars": ["T", "QVAPOR", "U", "V", "PH", "PHB"],
     "data": "wrfout",           "has_3d": True,  "multi": False},
    {"id": "palm_profile",        "name": "PALM 垂直廓线",
     "cat": CAT_PROFILE,          "vars": [],
     "data": "palm_output",      "has_3d": True,  "multi": False},

    # ── 四、时间序列与演变图 ──
    {"id": "t2_timeseries",       "name": "2m 温度时间序列",
     "cat": CAT_TIMESERIES,       "vars": ["T2"],
     "data": "wrfout",           "has_3d": False, "multi": True},
    {"id": "wind_timeseries",     "name": "10m 风速时间序列 + 风矢端图",
     "cat": CAT_TIMESERIES,       "vars": ["U10", "V10"],
     "data": "wrfout",           "has_3d": False, "multi": True},
    {"id": "psfc_timeseries",     "name": "地面气压时间序列",
     "cat": CAT_TIMESERIES,       "vars": ["PSFC"],
     "data": "wrfout",           "has_3d": False, "multi": True},
    {"id": "q2_timeseries",       "name": "2m 比湿时间序列",
     "cat": CAT_TIMESERIES,       "vars": ["Q2"],
     "data": "wrfout",           "has_3d": False, "multi": True},
    {"id": "precip_timeseries",   "name": "累积降水时间序列",
     "cat": CAT_TIMESERIES,       "vars": ["RAINC", "RAINNC"],
     "data": "wrfout",           "has_3d": False, "multi": True},
    {"id": "hodograph",           "name": "风矢端图 (Hodograph)",
     "cat": CAT_TIMESERIES,       "vars": ["U10", "V10"],
     "data": "wrfout",           "has_3d": False, "multi": True},
    {"id": "multi_domain_ts",     "name": "多域对比时间序列",
     "cat": CAT_TIMESERIES,       "vars": ["T2"],
     "data": "wrfout",           "has_3d": False, "multi": True},

    # ── 五、模型评估与统计诊断图 ──
    {"id": "scatter_obs",         "name": "模拟 vs 观测散点图",
     "cat": CAT_DIAGNOSTIC,       "vars": ["T2"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "bias_map",            "name": "偏差空间分布 (WRF − ERA5)",
     "cat": CAT_DIAGNOSTIC,       "vars": ["T2", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "rmse_map",            "name": "RMSE 空间分布",
     "cat": CAT_DIAGNOSTIC,       "vars": ["T2", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "taylor_diagram",      "name": "Taylor 图",
     "cat": CAT_DIAGNOSTIC,       "vars": ["T2"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "diff_map",            "name": "差值图 (Trial A − Trial B)",
     "cat": CAT_DIAGNOSTIC,       "vars": ["T2", "XLAT", "XLONG"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "boxplot",             "name": "箱线图 / 概率密度分布",
     "cat": CAT_DIAGNOSTIC,       "vars": ["T2"],
     "data": "wrfout",           "has_3d": False, "multi": False},
    {"id": "performance_table",   "name": "性能指标表",
     "cat": CAT_DIAGNOSTIC,       "vars": ["T2"],
     "data": "wrfout",           "has_3d": False, "multi": False},
]

# 索引：id → 条目
PLOT_INDEX: dict[str, dict] = {p["id"]: p for p in PLOT_CATALOG}

# ── 提示词：每张图的自然语言描述 ──────────────────────────────────────

PROMPTS: dict[str, str] = {

    # ═══════════════════════════════════════════════════════════════
    # 一、地形与网格设置图
    # ═══════════════════════════════════════════════════════════════

    "terrain_map": """\
数据源：geo_em 文件（每个嵌套域一个文件）
变量：HGT_M（地形高度，单位 m）；XLAT / XLONG（二维经纬度坐标）
网格尺寸：由文件决定

对每个嵌套域，用 cartopy PlateCarree 投影分别绘制地形高程图。使用 cmap="terrain"，图幅 10×8 英寸，dpi 150。
用 pcolormesh 绘制地形填色图，叠加 coastlines（linewidth=0.5）和 gridlines。
加 colorbar 标签 "Elevation (m)"。
标题格式 "Terrain Elevation — d0N (grid WxH)"。
如果有多域，排列为 2×2 或 1×N 子图统一展示，共享色标范围。
无 cartopy 时用 imshow 回退，cmap 保持 "terrain"。

跨源对比：如果 geo_em 中有 LANDMASK 变量，在右上角叠加 mask 轮廓线（linewidth=0.5，灰色虚线）。""",

    "landuse_map": """\
数据源：geo_em 文件（各嵌套域）
变量：LU_INDEX（土地利用类别索引）；XLAT / XLONG
网格尺寸：由文件决定

对每个嵌套域，用 cartopy PlateCarree 绘制土地利用分类图。使用 cmap="Set3" 或自定义分类色表（离散色标），图幅 10×8。
用 pcolormesh 绘制分类填色。
叠加 coastlines（linewidth=0.5）和 gridlines。
加 discrete colorbar，刻度为整数类别索引，标签 "Land Use Category"。
标题 "Land Use — d0N"。
如果有多域，排列展示并共享图例。
无 cartopy 时 imshow 回退，interpolation="nearest"（离散分类不得平滑）。

注意：LU_INDEX 值对应 USGS（24类）或 MODIS（20类）分类体系，colorbar 刻度应为整数。""",

    "domain_nesting": """\
数据源：嵌套域各层 geo_em 文件（d01/d02/d03/d04）
变量：HGT_M / XLAT / XLONG（任意一个，用于确定各域边界）
坐标系：从各文件读取经度/纬度范围

绘制单张地图，用 cartopy PlateCarree 展示所有嵌套域的边界框和相对位置。
最大域（d01）用 pcolormesh 绘制地形或土地利用作为底图（cmap="terrain" 或 "Set3"）。
在每个内层域边界用彩色矩形框标出域范围（不同颜色：d02=red，d03=blue，d04=green），linewidth=2。
在边界框中心标注 "d0N" 文本标签。
叠加 coastlines 和 gridlines，gridlines 标注经纬度。
标题 "Domain Configuration"。
加图例说明各域边框颜色对应的域编号。
图幅 10×10，dpi 150。""",

    "grid_resolution": """\
数据源：namelist.input（或用户提供）
信息：各域的 dx/dy（网格间距）、west_east/south_north（网格点数）
信息：各域的地理范围（从 geo_em 读取 XLAT/XLONG 边界）

用 cartopy PlateCarree 投影，绘制包含各域范围的示意图。
每个域用半透明矩形填充，内部标注 "d0N: dx=XMkm, Nx×Ny" 文本。
用箭头或色标表示分辨率从粗到细。
叠加 coastlines。
标题 "Grid Configuration — Nesting Ratio & Resolution"。
图幅 10×8。

如果有多域，列表方式展示 dx/dy 和各域地理范围的关系。""",

    "palm_static_fields": """\
数据源：PALM 静态 NetCDF 文件（如 _static 文件）
变量：根据文件内容自动检测，常见有 zs（地形）、buildings_2d（建筑物）、vegetation（植被）

用 matplotlib 绘制 PALM 的静态输入场。
图幅 10×8，dpi 150。
如果是地形场，用 cmap="terrain" 绘制 pcolormesh。
如果是建筑物场，用 cmap="binary" 或 "gray" 表示建筑位置（有=1，无=0）。
如果是植被场，用 cmap="Greens"。
加 colorbar，标题标注变量名和单位。
坐标轴标签 "x (m)" / "y (m)"，保持纵横比 aspect="equal"。
标题 "PALM Static — {variable_name}"。

注意：PALM 的坐标是笛卡尔坐标（米），非经纬度，不要使用 cartopy。""",

    # ═══════════════════════════════════════════════════════════════
    # 二、空间水平分布图
    # ═══════════════════════════════════════════════════════════════

    "t2_map": """\
数据源：wrfout_d0N 文件
变量：T2（2m温度，单位 K）；坐标 XLAT / XLONG（二维经纬度）
网格尺寸：从文件读取 west_east / south_north；默认取最后时间步（time_index=-1）

用 matplotlib + cartopy 绘制。使用 PlateCarree 投影，图幅 10×8 英寸，dpi 150。
用 pcolormesh 绘制 T2 的空间填色图，colormap 使用 RdYlBu_r（红高蓝低）。
叠加 cartopy 的海岸线（linewidth=0.5）和国界线（linewidth=0.3）。
添加 gridlines，draw_labels=True，只保留左和下标签。
加 colorbar，shrink=0.8，标签 "Temperature (K)"。
用 "k+"（markersize=10, markeredgewidth=2）标记域中心经纬度。
标题 "2m Temperature — d0N"，副标题网格尺寸和时间步。
plt.tight_layout() 后保存 PNG。

如果 cartopy 不可用：用 imshow 回退，cmap=RdYlBu_r，origin="lower"，aspect="auto"。

跨源对比：如果有 ERA5 同期的 T2 数据文件，读取同时间步的 t2m 用同样投影绘制在右侧子图，标题 "ERA5"，两张图共享 colorbar 范围。""",

    "wind_map": """\
数据源：wrfout_d0N 文件
变量：T2（背景温度，K）、U10（10m 纬向风，m/s）、V10（10m 经向风，m/s）
坐标：XLAT / XLONG；默认取最后时间步

用 cartopy PlateCarree 投影，图幅 10×8。
先用 pcolormesh 绘制 T2 背景（RdYlBu_r，alpha=0.9），叠加 coastlines 和 gridlines。
加 colorbar 标 "T2 (K)"。
在 T2 上叠加 quiver 风场矢量：U10/V10 以 skip=2 子采样（每2个点取1个），scale=100，width=0.003，黑色 alpha=0.7。
添加 quiverkey 标注 "5 m/s"（位置 0.9, 1.02）。
标题 "10m Wind Field — d0N"，副标题网格尺寸和时间步。
tight_layout 后保存 PNG。无 cartopy 时 imshow 回退。

跨源对比：如果有 ERA5 同区域同时间的 10m 风场数据，在右侧子图用同样方式绘制 ERA5 的风场（风矢量使用白色或不同颜色），图例区分 WRF / ERA5。""",

    "wspd_map": """\
数据源：wrfout_d0N 文件
变量：U10、V10（计算风速 WSPD10 = sqrt(U10²+V10²)，单位 m/s）
坐标：XLAT / XLONG；默认取最后时间步

用 cartopy PlateCarree 投影，图幅 10×8。
用 pcolormesh 绘制风速填色，colormap 使用 "viridis" 或 "plasma"（低=暗紫，高=亮黄）。
叠加 coastlines（linewidth=0.5）和 gridlines。
加 colorbar 标签 "Wind Speed (m/s)"。
标题 "10m Wind Speed — d0N"。
无 cartopy 时 imshow 回退。

跨源对比：如有 ERA5 同期 10m 风速，右侧子图并列对比。""",

    "psfc_map": """\
数据源：wrfout_d0N 文件
变量：PSFC（地面气压，单位 Pa，建议转换为 hPa）
坐标：XLAT / XLONG；默认取最后时间步

用 cartopy PlateCarree 投影，图幅 10×8。
用 pcolormesh 绘制气压分布，colormap 使用 "coolwarm"（低=蓝，高=红）。
叠加 coastlines（linewidth=0.5）和 gridlines。
加 colorbar 标签 "Pressure (hPa)"（注意将 Pa 转换为 hPa）。
标题 "Sea Level Pressure — d0N"。
无 cartopy 时 imshow 回退。

跨源对比：如有 ERA5 同期海平面气压，在右侧子图并列绘制，对比气压梯度和天气系统位置。""",

    "q2_map": """\
数据源：wrfout_d0N 文件
变量：Q2（2m 比湿，单位 kg/kg，建议转换为 g/kg）
坐标：XLAT / XLONG；默认取最后时间步

用 cartopy PlateCarree 投影，图幅 10×8，dpi 150。
用 pcolormesh 绘制湿度分布，colormap 使用 "Greens" 或 "BuGn"（干=浅，湿=深）。
叠加 coastlines（linewidth=0.5）和 gridlines。
加 colorbar 标签 "Q2 (g/kg)"（注：原始单位为 kg/kg，需 ×1000）。
标题 "2m Specific Humidity — d0N"。
无 cartopy 时 imshow 回退。""",

    "precip_map": """\
数据源：wrfout_d0N 文件（最后一个文件或最后时间步）
变量：RAINC（积云降水，mm）+ RAINNC（格点降水，mm）= 总降水
坐标：XLAT / XLONG

用 cartopy PlateCarree 投影，图幅 10×8。
用 pcolormesh 绘制总降水（RAINC + RAINNC）填色，colormap 使用 "Blues" 或 "YlGnBu"（低=浅蓝，高=深蓝）。
叠加 coastlines（linewidth=0.5）和 gridlines。
加 colorbar 标签 "Total Precipitation (mm)"。
标题 "Accumulated Precipitation — d0N"。

如果总降水值全部为 0 或非常小，在图上标明 "No significant precipitation"。
如果有 RAINC 和 RAINNC 各自的数据，可以用 1×2 子图分别显示积云和格点降水的贡献。
无 cartopy 时 imshow 回退。

跨源对比：如有 ERA5 同期总降水数据，用右侧子图对比分布。""",

    "pblh_map": """\
数据源：wrfout_d0N 文件
变量：PBLH（边界层高度，单位 m）
坐标：XLAT / XLONG；默认取最后时间步

用 cartopy PlateCarree 投影，图幅 10×8。
用 pcolormesh 绘制 PBLH，colormap 使用 "plasma"。
叠加 coastlines（linewidth=0.5）和 gridlines。
加 colorbar 标签 "PBL Height (m)"。
标题 "Planetary Boundary Layer Height — d0N"。
无 cartopy 时 imshow 回退。

跨源对比：如有 ERA5 同期边界层高度，右侧子图对比。""",

    "flux_map": """\
数据源：wrfout_d0N 文件
变量：HFX（感热通量，W/m²）、LH（潜热通量，W/m²）
坐标：XLAT / XLONG；默认取最后时间步

1×2 子图布局，图幅 12×5。左图 HFX，右图 LH。
用 cartopy PlateCarree 投影，colormap 使用 "RdBu_r"（负=蓝，正=红，自动对称色标）。
叠加 coastlines 和 gridlines。加 colorbar。
左标题 "Sensible Heat Flux — d0N"，右标题 "Latent Heat Flux — d0N"。
无 cartopy 时 imshow 回退。""",

    "radiation_map": """\
数据源：wrfout_d0N 文件
变量：SWDOWN（向下短波辐射，W/m²）、GLW（向下长波辐射，W/m²）
坐标：XLAT / XLONG；默认取最后时间步，如果模拟时长跨夜可取多个时间步对比

1×2 子图布局，图幅 12×5。
左图 SWDOWN colormap="hot"（暖色表辐射强度），右图 GLW colormap="cool"（冷色表红外辐射）。
cartopy PlateCarree 投影，coastlines + gridlines。加 colorbar。
标题 "Shortwave Downward — d0N" / "Longwave Downward — d0N"。
无 cartopy 时 imshow 回退。""",

    "pressure_850": """\
数据源：wrfout_d0N 文件
变量：U、V（风分量）、T（温度）、PH、PHB（地势高度，需插值到 850hPa 等压面）
坐标：XLAT / XLONG；默认取最后时间步

用 wrf-python 的 wrf.interplevel 或手动插值将变量插值到 850hPa 等压面。
用 cartopy PlateCarree 投影，图幅 10×8。
绘制等压面高度场（contour lines，黑色，线宽 1.0，标注高度值），用 pcolormesh 绘制温度场（cmap="RdBu_r"）作为背景色。
叠加风场 quiver（skip=2）。
coastlines + gridlines + colorbar。
标题 "850hPa — Geopotential Height + Temperature + Wind — d0N"。
无 cartopy 用 imshow。无 wrf-python 用 interpolation 手动近似。""",

    "pressure_500": """\
数据源：wrfout_d0N 文件
变量：U、V、T、PH、PHB（插值到 500hPa）
坐标：XLAT / XLONG；最后时间步

方法与 850hPa 相同。重点：500hPa 通常关注槽脊分布。
用等高线绘制位势高度场，温度填色背景。
标题 "500hPa — d0N"。
可用 "viridis" 或 RdBu_r 填色温度，配合黑色等高线。

跨源对比：如有 ERA5 500hPa 位势高度，叠加虚线等高线对比环流形势。""",

    "pressure_200": """\
数据源：wrfout_d0N 文件
变量：U、V、T、PH、PHB（插值到 200hPa）
坐标：XLAT / XLONG；最后时间步

方法与上述等压面相同。200hPa 重点关注高空急流。
在 pcolormesh 填色风速（WSPD=sqrt(U²+V²)）上用 quiver 叠加风场矢量。
colormap 使用 "plasma" 或 "jet" 突出急流核。
colorbar 标签 "Wind Speed (m/s)"。
叠加等高线标注位势高度。
标题 "200hPa — Wind Speed & Jet Stream — d0N"。""",

    "cape_map": """\
数据源：wrfout_d0N 文件
变量：CAPE（对流有效位能，J/kg）、CIN（对流抑制，J/kg）
坐标：XLAT / XLONG；最后时间步

1×2 子图布局，图幅 12×5。左图 CAPE，右图 CIN。
cartopy PlateCarree，coastlines + gridlines。
左图 cmap="RdPu"（暖色表高 CAPE），colorbar "CAPE (J/kg)"。
右图 cmap="Blues_r"（CIN 通常取绝对值），colorbar "CIN (J/kg)"。
标题 "CAPE — d0N" / "CIN — d0N"。无 cartopy 时 imshow 回退。

如果 CAPE 全为 0，在图上注明 "No convective instability detected"。""",

    # ═══════════════════════════════════════════════════════════════
    # 三、垂直剖面与层结曲线图
    # ═══════════════════════════════════════════════════════════════

    "wind_profile": """\
数据源：wrfout_d0N 文件
变量：U、V（3D 风分量，单位 m/s）；PH、PHB（地势高度，转换为 km）
位置：域中心格点（cx=nx//2, cy=ny//2）；最后时间步
高度：由 PH+PHB 解交错后 / 9.81 转换为 km

1×2 子图布局，sharey=True，图幅 10×8，dpi 150。
左图绘制风速廓线：U 分量（红色虚线，alpha=0.5）、V 分量（绿色虚线，alpha=0.5）、总风速 WSPD=sqrt(U²+V²)（蓝色实线，linewidth=2）。
添加图例（lower right），x 标签 "Wind Speed (m/s)"，y 标签 "Height (km)"。
右图绘制风向廓线：用 arctan2(U, V) 计算风向并转换为 0-360°，黑色实线 linewidth=2。
x 标签 "Wind Direction (deg)"，x 范围 (0, 360)。
网格 alpha=0.3。两个子图 y 范围从 min(height) 到 max(height)。
标题 "Vertical Wind Profile — d0N (domain center)"。

跨源对比：如果有 ERA5 同位置的风廓线，用黑色虚线叠加在左图上，图例标注 "ERA5"。""",

    "temperature_profile": """\
数据源：wrfout_d0N 文件
变量：T（扰动位温，K）+ 300K = 全温度；QVAPOR（比湿，kg/kg→g/kg）
PH、PHB（高度 km）；域中心格点；最后时间步

1×2 子图布局，sharey=True，图幅 10×8。
左图绘制温度廓线（红色实线，linewidth=2）。
叠加干绝热递减率参考线（黑色虚线 "--"，linewidth=1，alpha=0.3）：从地面温度按 9.8 K/km 递减。
如有足够的垂直层数（>2 层），显示图例标 "Dry adiabatic"。
x 标签 "Temperature (K)"，网格 alpha=0.3。
右图绘制比湿廓线（蓝色实线，linewidth=2），x 标签 "Specific Humidity (g/kg)"。
左 y 标签 "Height (km)"，两个子图网格 alpha=0.3。
标题 "Temperature & Humidity Profile — d0N (domain center)"。

跨源对比：如有 ERA5 同位置温湿廓线，用虚线叠加对比。""",

    "qvapor_profile": """\
数据源：wrfout_d0N 文件
变量：QVAPOR（水汽混合比，kg/kg→g/kg）；PH、PHB（高度 km）
域中心格点；最后时间步

单图，图幅 8×8，dpi 150。
绘制 QVAPOR 垂直廓线（蓝色实线，linewidth=2）。
x 标签 "QVAPOR (g/kg)"，y 标签 "Height (km)"。
网格 alpha=0.3。
标题 "Specific Humidity Profile — d0N (domain center)"。
如有需要，添加平均值标注。""",

    "theta_profile": """\
数据源：wrfout_d0N 文件
变量：T（计算位温 θ = T + 300K）；PH、PHB（高度 km）
域中心格点；最后时间步

单图，图幅 8×8。
绘制位温廓线（黑色实线，linewidth=2）。
x 标签 "Potential Temperature θ (K)"，y 标签 "Height (km)"。
网格 alpha=0.3。
标题 "Potential Temperature Profile — d0N"。

如果位温随高度递增（dθ/dz > 0），标注 "Stable stratification"。
如有中性层（dθ/dz ≈ 0），标注该层高度范围。""",

    "w_profile": """\
数据源：wrfout_d0N 文件
变量：W（3D 垂直速度，m/s）；PH、PHB（高度 km）
域中心格点；最后时间步

单图，图幅 8×8。
绘制垂直速度廓线（紫色实线，linewidth=2）。
用 axvline(x=0) 画零线（灰色虚线），方便判断上升/下沉。
x 标签 "Vertical Velocity (m/s)"，y 标签 "Height (km)"。
正值为上升运动，负值为下沉。
标题 "Vertical Velocity Profile — d0N (domain center)"。""",

    "cross_section_lat": """\
数据源：wrfout_d0N 文件
变量：用户选定的变量（如 T、U、QVAPOR）；PH、PHB（高度 km）
坐标：固定经度（中心经度），所有纬度范围；最后时间步

用 matplotlib 绘制纬向-高度垂直剖面。
x 轴为纬度，y 轴为高度（km）。用 pcolormesh 或 contourf 绘制变量的垂直剖面。
根据变量选择 colormap：温度用 RdBu_r，风用 viridis，湿度用 Greens。
加 colorbar，标签标明变量和单位。
x 标签 "Latitude"，y 标签 "Height (km)"。
用 contour 叠加等值线（可选）。
标题 "{variable_name} Cross-section — d0N (at lon={value}°)"
图幅 10×7。

如果用户未指定变量，默认用温度 T。""",

    "cross_section_lon": """\
数据源：wrfout_d0N 文件
变量：用户选定；PH、PHB（高度 km）
坐标：固定纬度（中心纬度），所有经度范围；最后时间步

与跨经向剖面方法相同，x 轴为经度。
标题 "{variable_name} Cross-section — d0N (at lat={value}°)"
图幅 10×7。""",

    "cross_section_path": """\
数据源：wrfout_d0N 文件
变量：用户选定；PH、PHB（高度 km）；XLAT / XLONG
坐标系：经纬度坐标；两点间沿大圆路径插值

定义起点和终点经纬度，沿两点连线提取剖面数据。
用插值（scipy.interpolate 或手动线性插值）获取沿路径的变量值。
x 轴为沿路径距离（km），y 轴为高度（km）。
用 pcolormesh 绘制垂直剖面。
加 colorbar，x 标签 "Distance (km)"，y 标签 "Height (km)"。
标题 "{variable_name} Cross-section — d0N ({start_lat},{start_lon} → {end_lat},{end_lon})"
图幅 12×6。
注意：需用户提供起点和终点经纬度坐标。""",

    "skewt": """\
数据源：wrfout_d0N 文件
变量：T（温度，K→°C）、QVAPOR（计算露点 Td）、U/V（风）
PH、PHB（气压，Pa→hPa）；域中心格点；最后时间步

用 matplotlib 绘制 Skew-T log-P 探空图。
x 轴为温度（°C），y 轴为气压（hPa，对数坐标，上低下高）。
绘制温度廓线（红色实线，linewidth=2）和露点廓线（蓝色实线，linewidth=2）。
在右侧添加风羽图（barbs），表示各高度的风向风速。
叠加干绝热线（浅红虚线）、湿绝热线（浅绿虚线）和饱和混合比线（浅蓝虚线）作为参考。
添加 CAPE 和 CIN 的填色区域（CAPE 用红色填充，CIN 用蓝色填充）。
标题 "Skew-T Log-P — d0N (domain center)"，标注 CAPE/CIN 数值。
图幅 10×10。

注意：如果 wrfout 没有 CAPE 变量，从温湿廓线自行计算。
如果没有 metpy 等库，可以简化绘制（去掉绝热线，只画 T/Td 和风）。""",

    "palm_profile": """\
数据源：PALM 输出 NetCDF 文件（3D 数据）
变量：根据文件内容自动检测（常见：w（垂直速度）、theta（位温）、u/v（风速））
坐标：z（高度，m）；取域中心列（nx//2, ny//2）

单图布局，图幅 8×8。
用 matplotlib 绘制 PALM 域中心列的垂直廓线。
x 标签根据变量变化：如 "w (m/s)"、"theta (K)"、"u (m/s)"。
y 标签 "Height (m)"。
网格 alpha=0.3。标题 "PALM Profile — {variable_name} (domain center)"。

可以同时绘制多个变量在 1×N 子图中。
注意：PALM 使用笛卡尔坐标（米），z 轴为高度。""",

    # ═══════════════════════════════════════════════════════════════
    # 四、时间序列与演变图
    # ═══════════════════════════════════════════════════════════════

    "t2_timeseries": """\
数据源：wrfout_d0N 所有时间步文件（按时间排序）
变量：T2（2m温度，K）
提取：对每个文件/时间步做空间平均 = mean(T2)，同时记录 min(T2) 和 max(T2)

1×2 子图布局，图幅 12×5，dpi 150。
左图：绘制 mean T2 随时间步变化的折线（"-o" 线型，linewidth=2），
     用 fill_between 在 min 和 max 之间填充浅色区域（alpha=0.1，颜色与主折线一致），
     表示空间变异范围。x "Time step" / y "T2 (K)"。网格 alpha=0.3。
右图：绘制 T2 范围 (max−min) 随时间步变化（"-o"，linewidth=2），
     表示空间变异性。x "Time step" / y "T2 Range (K)"。网格。
颜色使用 tab10 色谱的第一种颜色。
左标题 "T2 Mean (shaded: min−max)"，右标题 "T2 Spatial Variability"。
如需显示时间标签而非步数编号，从 wrfout 的 Times 变量读取实际时间。

跨源对比：如有 ERA5 同区域同时间的 2m 温度时序，用虚线（"--"）叠加在左图上。
如有自动站观测数据，用散点（"o" markers）叠加。图例标注 "ERA5" 和 "Obs"。""",

    "wind_timeseries": """\
数据源：wrfout_d0N 所有时间步文件
变量：U10、V10；计算 WSPD10 = sqrt(U10²+V10²) 做空间平均

1×2 子图布局，图幅 12×5，dpi 150。
左图：平均 WSPD10 随时间步折线（"-o"，linewidth=2），
     fill_between 填充 0 到 max(WSPD10) 之间（alpha=0.1）。
     x "Time step" / y "Wind Speed (m/s)"。网格。
右图：风矢端图（Hodograph）— 平均 U10 为 x、平均 V10 为 y 的散点+折线。
     用 "-o" 连接各时间步，标记时间步序号或时间。
     axhline(y=0, color="gray", lw=0.5)；axvline(x=0, color="gray", lw=0.5)。
     x "U10 (m/s)" / y "V10 (m/s)"。网格。axes equal。

跨源对比：如有 ERA5 同期风速时序，左图叠加虚线。""",

    "psfc_timeseries": """\
数据源：wrfout_d0N 所有时间步
变量：PSFC（地面气压，Pa→hPa），做空间平均

单图，图幅 10×5，dpi 150。
绘制平均气压时序线（"-o"，linewidth=2），标注 min/max 范围填充。
x "Time step" / y "Pressure (hPa)"。
网格 alpha=0.3。标题 "Surface Pressure — d0N"。

跨源对比：如有 ERA5 同期地面气压，叠加虚线。注意 ERA5 的 sp 变量单位为 Pa，需统一。""",

    "q2_timeseries": """\
数据源：wrfout_d0N 所有时间步
变量：Q2（2m 比湿，kg/kg→g/kg），做空间平均

单图，图幅 10×5。绘制平均比湿时序线（"-o"，linewidth=2，绿色）。
x "Time step" / y "Q2 (g/kg)"。网格。
标题 "2m Specific Humidity — d0N"。""",

    "precip_timeseries": """\
数据源：wrfout_d0N 所有时间步文件
变量：RAINC、RAINNC（累积降水，mm）
注意：这是累积量，dt 累积 = current - previous，或直接绘制累积曲线

1×2 子图布局，图幅 12×5。
左图：累积总降水（RAINC+RAINNC）随时间步变化曲线（蓝色，"-o"）。
     也可分别显示积云和格点降水的累积量（两条线）。
右图：每时间步的降水增量（dt 累积，即柱状图）。
x "Time step" / y "Accumulated Precipitation (mm)" / "Precipitation Increment (mm)"。
标题 "Precipitation — d0N"。

如有长时间模拟（多天），x 轴标注日期时间。""",

    "hodograph": """\
数据源：wrfout_d0N 所有时间步文件
变量：U10、V10（10m 风的纬向和经向分量）

单图，图幅 8×8（正方形，保持纵横比）。
用 matplotlib 绘制 U10 vs V10 的散点-折线图（"-o"，linewidth=2，color="black"）。
每个点标注时间步序号或实际时间标签。
axhline(y=0, color="gray", lw=0.5)；axvline(x=0, color="gray", lw=0.5)。
x 轴和 y 轴范围一致（aspect equal），确保风矢端图不变形。
x "U10 (m/s)" / y "V10 (m/s)"。网格。
标题 "10m Wind Hodograph — d0N"。

如有 ERA5 同期 U10/V10 数据，用红色虚线叠加对比。""",

    "multi_domain_ts": """\
数据源：所有嵌套域的 wrfout 文件（d01/d02/d03/d04）
变量：用户指定（默认 T2），做各域的空间平均

单图，图幅 10×6，dpi 150。
从各域提取同变量的空间平均时间序列，在同一张图上绘制多条折线。
每个域一种颜色（tab10 色谱），线型 "-o"，linewidth=2。
添加图例标明各域，图例位置 "best"。
x "Time step" / y "{variable} ({unit})"。网格 alpha=0.3。
标题 "Multi-domain {variable} Timeseries"。

注意：各域的时间步数可能不同（因为嵌套域输出频率可能不同），需对齐时间轴或分别标 x 轴。""",

    # ═══════════════════════════════════════════════════════════════
    # 五、模型评估与统计诊断图
    # ═══════════════════════════════════════════════════════════════

    "scatter_obs": """\
数据源：WRF wrfout（模拟值）+ ERA5 或观测数据（参考值）
变量：用户指定的变量（默认 T2，K）
提取：各格点的值逐格点配对

用 matplotlib 绘制散点图。x 轴为观测/再分析值，y 轴为 WRF 模拟值。
每个点对应一个格点，点颜色用半透明（alpha=0.5），点大小用小值。
绘制 1:1 线（黑色虚线，label="1:1 line"）。
用线性回归拟合趋势线（红色实线），显示拟合方程。
在左上角或右下角标注统计指标：
  - 相关系数 R
  - 均方根误差 RMSE
  - 平均偏差 MBE
  - 样本数 N
x 标签 "Observed / ERA5"，y 标签 "WRF simulated"，图例。
图幅 8×8，dpi 150。网格 alpha=0.3。
标题 "WRF vs ERA5 — {variable}"。

注意：需要将 WRF 和 ERA5 数据插值到同一网格或对应格点。""",

    "bias_map": """\
数据源：WRF wrfout（模拟值）+ ERA5 或观测（参考值）
变量：用户指定（默认 T2，K）
坐标：XLAT / XLONG

用 cartopy PlateCarree 投影，图幅 10×8。
计算 bias = WRF − ERA5（每个格点的差值）。
用 pcolormesh 绘制偏差空间分布，colormap 使用 "RdBu_r"，自动对称色标（−max|bias|, +max|bias|）。
叠加 coastlines（linewidth=0.5）和 gridlines。
加 colorbar 标签 "{variable} Bias (WRF−ERA5)"。
标题 "{variable} Bias Map — d0N"。
在标题或图例旁标注区域平均偏差（Mean Bias）。

注意：需要将 ERA5 插值到 WRF 网格上（用 xarray 的 interp 或 scipy.interpolate）。""",

    "rmse_map": """\
数据源：WRF wrfout + ERA5（逐时间步计算 RMSE，然后取时间平均或最终时刻）
变量：用户指定（默认 T2）
坐标：XLAT / XLONG

与 bias_map 方法相同。计算每个格点的 RMSE（如有多个时间步则 RMSE = sqrt(mean((WRF−ERA5)²))）。
用 pcolormesh 绘制 RMSE 空间分布，colormap 使用 "YlOrRd" 或 "hot"（低=浅黄，高=红），
colorbar 标签 "RMSE ({unit})"。
标题 "{variable} RMSE — d0N"。叠加 coastlines 和 gridlines。""",

    "taylor_diagram": """\
数据源：WRF wrfout + ERA5 或观测
变量：用户指定（默认 T2）
提取：域内所有格点的空间分布，计算统计量

用 matplotlib 绘制 Taylor 图：
- 极坐标，半径=标准化标准差（观测标准差归一化为 1）
- 角度=反余弦(相关系数)
- 每个模型/域为一个点，用不同颜色和标记

轴：右 y "Standardized Deviations (Normalized)"，上 x 标注相关系数刻度。
参考点：观测在 (1, 0) 处，用黑色圆形标记。
添加 RMS 误差的虚线同心半圆（标注）。
图幅 8×8，dpi 150。
标题 "Taylor Diagram — {variable} (d0N)".

注意：Taylor 图至少需要 2 个对比源才能体现价值。只有 WRF vs ERA5 时能画但信息量有限。
如有多个 trial 或多个域可以同时对比。""",

    "diff_map": """\
数据源：两个 trial 的同域 wrfout 文件（如 trial_001/d03 和 trial_002/d03）
变量：用户指定（默认 T2，K）
坐标：XLAT / XLONG；相同时间步对比

用 cartopy PlateCarree 投影，图幅 10×8。
计算 diff = trial_B − trial_A。
用 pcolormesh 绘制差值场，colormap 使用 "RdBu_r" 自动对称色标（−max|diff|, +max|diff|）。
叠加 coastlines（linewidth=0.5）和 gridlines。
加 colorbar 标签 "{variable} Difference ({unit})"。
标题 "{variable} Difference (Trial B − Trial A) — d0N"。
在图下方标注两个 trial 的索引或标识。

如果同时有多个域，排列子图展示各域的差值图。""",

    "boxplot": """\
数据源：wrfout 一个或多个域 / 一个或多个 trial / 或 WRF 与 ERA5 对比
变量：用户指定（默认 T2，K）
提取：所有格点值的集合

用 matplotlib 绘制箱线图或概率密度图。
箱线图：每个箱体对应一个数据集（每个域或每个 trial），显示中位数、四分位距、离群值。
x 轴为域或 trial 标签，y 轴为变量值。
用不同颜色区分不同来源（WRF vs ERA5）。
网格 alpha=0.3。图幅 10×6。
标题 "Boxplot — {variable} Distribution"。

或者用概率密度图（kdeplot 或直方图），在同一坐标系中绘制多条密度曲线，用不同颜色区分。""",

    "performance_table": """\
数据源：WRF wrfout + ERA5/观测
变量：用户指定或多个变量
提取：各变量的统计指标

创建一个汇总表格图（用 matplotlib.table 或手动绘制）。
行：变量或域。列：RMSE / MBE / MAE / 相关系数 R / 样本数
用 colormap 对数值进行颜色编码（如 RdBu_r 表示偏差，Blues 表示 RMSE 大小）。
标题 "Model Performance Metrics — d0N"。
图幅根据行数列数自适应。
注意数据以科学计数法或小数表示。

跨源对比：如有多个 trial 或多个观测源，用行分组。""",
}

# ── 每个分类的推荐图（场景1用前3张） ──────────────────────────────

RECOMMENDED_PER_CATEGORY: dict[str, list[str]] = {
    CAT_TERRAIN:     ["terrain_map", "landuse_map", "domain_nesting"],
    CAT_SPATIAL:     ["t2_map", "wind_map", "t2_map"],  # 场景1推荐: t2_map + wind_map + 可选
    CAT_PROFILE:     ["wind_profile", "temperature_profile", "skewt"],
    CAT_TIMESERIES:  ["t2_timeseries", "wind_timeseries", "hodograph"],
    CAT_DIAGNOSTIC:  ["scatter_obs", "bias_map", "taylor_diagram"],
    CAT_ENERGY:      ["flux_map", "radiation_map"],
    CAT_CLOUD:       ["precip_map"],
}

# ── 默认推荐（场景1：用户说"分析结果"时的3张） ──────────────────────

DEFAULT_RECOMMENDATIONS = ["wind_map", "t2_map", "t2_timeseries"]

# ── 辅助函数 ──────────────────────────────────────────────────────────

def get_category_summary(cat: str) -> list[dict]:
    """返回某分类下所有图的基本信息列表。"""
    return [p for p in PLOT_CATALOG if p["cat"] == cat]


def get_plot_ids_by_category(cat: str) -> list[str]:
    """返回某分类下的所有 plot_id。"""
    return [p["id"] for p in PLOT_CATALOG if p["cat"] == cat]


def get_available_plots(
    detected_vars: set[str],
    has_3d: bool,
    multi_time: bool,
    has_sibling_trials: bool = False,
    era5_available: bool = False,
    palm_available: bool = False,
) -> list[dict]:
    """根据 wrfout 探测结果筛选当前数据可画的图。

    Args:
        detected_vars: wrfout 中检测到的变量集
        has_3d: 是否有 3D 变量（U/V/T/QVAPOR/PH/PHB）
        multi_time: 是否有多个时间步
        has_sibling_trials: 是否有同级 trial 可对比
        era5_available: ERA5 数据是否可用
        palm_available: PALM 输出是否可用

    Returns:
        可绘图列表（PLOT_CATALOG 子集）
    """
    available = []
    for p in PLOT_CATALOG:
        if p["has_3d"] and not has_3d:
            continue
        if p["multi"] and not multi_time:
            continue
        # 变量检查：所需变量至少有一个存在于 wrfout
        if p["vars"]:
            if not any(v in detected_vars for v in p["vars"]):
                continue
        # 特殊数据源检查
        if p["data"] == "palm_output" and not palm_available:
            continue
        if p["data"] == "palm_input" and not palm_available:
            continue
        if p["id"] == "diff_map" and not has_sibling_trials:
            continue
        if p["id"] in ("scatter_obs", "bias_map", "rmse_map", "taylor_diagram",
                       "performance_table") and not era5_available:
            continue
        available.append(p)
    return available


def get_prompt(plot_id: str, **fmt_kwargs) -> str:
    """获取指定图的提示词，可选格式化参数。"""
    prompt = PROMPTS.get(plot_id, "")
    if not prompt:
        return f"（暂无此图的提示词：{plot_id}）"
    if fmt_kwargs:
        try:
            prompt = prompt.format(**fmt_kwargs)
        except KeyError:
            pass  # 部分替换，不影响
    return prompt


def get_recommendations(
    detected_vars: set[str],
    has_3d: bool,
    multi_time: bool,
    has_sibling_trials: bool = False,
    era5_available: bool = False,
    palm_available: bool = False,
    n: int = 3,
) -> list[dict]:
    """获取默认推荐图（场景1）。"""
    available = get_available_plots(
        detected_vars, has_3d, multi_time,
        has_sibling_trials, era5_available, palm_available,
    )
    avail_ids = {p["id"] for p in available}

    # 按默认推荐优先级取
    result = []
    for pid in DEFAULT_RECOMMENDATIONS:
        if pid in avail_ids:
            result.append(PLOT_INDEX[pid])
            if len(result) >= n:
                break

    # 如果不足 n 个，从可用列表中补
    if len(result) < n:
        for p in available:
            if p["id"] not in {r["id"] for r in result}:
                result.append(p)
                if len(result) >= n:
                    break
    return result


def get_categories_with_counts(
    detected_vars: set[str],
    has_3d: bool,
    multi_time: bool,
    has_sibling_trials: bool = False,
    era5_available: bool = False,
    palm_available: bool = False,
) -> list[dict]:
    """返回各分类名称 + 可用数量（场景2/3用）。"""
    available = get_available_plots(
        detected_vars, has_3d, multi_time,
        has_sibling_trials, era5_available, palm_available,
    )
    from collections import Counter
    cat_counts = Counter(p["cat"] for p in available)
    return [
        {"cat": cat, "count": cat_counts.get(cat, 0)}
        for cat in CATEGORY_ORDER
        if cat_counts.get(cat, 0) > 0
    ]
