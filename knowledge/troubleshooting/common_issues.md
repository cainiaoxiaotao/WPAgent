# WRF 常见错误与诊断

## 运行时崩溃

### CFL 违例 (Courant-Friedrichs-Lewy)

**现象**: rsl.error.0000 中出现 `blowing up` 或 `cfl` 关键字，模型发散。

**常见原因**:
- 时间步长过大 → 减小 `time_step`（经验公式：`≤ 6×dx_km`）
- 地形过于陡峭 → 增加 `e_vert` 或在 `&dynamics` 中启用 `w_damping=1`
- 物理方案不匹配 → 检查 PBL-SFCLAY 配对
- 初始场与边界条件不匹配 → 确认 `num_metgrid_levels` 正确

**修复步骤**:
1. 检查 CFL 发生的位置（经纬度、高度）
2. 如果是局部地形导致 → 启用 `diff_opt=2, km_opt=4`
3. 如果是全局 → `time_step = time_step × 0.7`
4. 最内层 dx≤3km 时 time_step 上限 60s

### NaN 发散

**现象**: wrfout 中出现 NaN 值，或 rsl 日志出现 `NaN` 警告。

**常见原因**:
- `p_top_requested` 过高导致模式顶层不稳定 → 设为 5000 Pa
- 垂直层数不足 → 至少 30 层，对流许可至少 40 层
- 积云方案在 dx≤5km 时开启 → 最内层 `cu_physics=0`

### 内存不足

**现象**: `Segmentation fault` 或 `Killed` 退出。

**检查方法**:
```
# 计算网格总点数
e_we × e_sn × e_vert × max_dom × 每个格点约 200 bytes
# 例如 1000×1000×50×4×200 ≈ 40 GB
```

**修复**: 减少网格规模或增加节点数。

## 输出文件问题

### wrfout 文件写锁定 (io_form=2)

**现象**: WRF 运行期间尝试读取 wrfout 时出现 `HDF error` 或 `Unknown file format`。

**原因**: io_form=2 (HDF5) 时 WRF 写锁定 wrfout 文件，其他进程不能读。

**解决方案**:
```bash
cp wrfout_d01_* /tmp/wrfout_d01_read.nc
# 读取 /tmp/wrfout_d01_read.nc
```

### HDF5 版本不匹配

**现象**: `Unknown file format` 或 `HDF error` 错误。

**原因**: 编译 WRF 时用的 HDF5 版本与运行环境版本不一致。

**修复**: 使用 `io_form=1` (netCDF classic) 彻底规避此问题。

### "Cannot open file" wrfout

**现象**: WRF 运行成功但 wrfout 未生成。

**检查**:
1. `rsl.error.0000` 中是否有 `SUCCESS COMPLETE WRF` → 未完成则需排查崩溃原因
2. `history_interval` 是否大于模拟总时长 → 输出间隔应小于模拟时长
3. 磁盘空间是否充足 → `df -h`

## 嵌套域问题

### 嵌套域无输出

**原因**:
- `input_from_file` 未设为 `.true.` 对应域
- 嵌套域范围超出父域边界
- `parent_grid_ratio` 不整除父域 dx

### 嵌套域边界不匹配

**现象**: 子域输出在边界处出现跳变或不连续。

**原因**: `spec_zone` + `relax_zone` 不等于 `spec_bdy_width`。

**修复**: `spec_bdy_width=5, spec_zone=1, relax_zone=4`（总计 5）。

## WPS 问题

### geogrid 无法找到地形数据

**现象**: `geogrid.exe` 报 `ERROR: Could not find file`。

**修复**: 检查 `namelist.wps` 中 `geog_data_path` 指向正确的地形数据目录。

### metgrid 无法匹配

**现象**: `metgrid.exe` 报 `ERROR: Mismatch between`。

**原因**: ungrib 输出的中间文件与 geogrid 的投影参数不匹配。

**修复**: 确保 `namelist.wps` 中 `map_proj`, `dx`, `dy`, `ref_lat`, `ref_lon` 一致。

## 验证检查

### 常用 ncdump 命令

```bash
# 检查变量是否存在
ncdump -h wrfout_d01_2000-01-24_12:00:00 | grep T2

# 检查 Times
ncdump -v Times wrfout_d01_2000-01-24_12:00:00

# 检查域范围
ncdump -h wrfout_d01_2000-01-24_12:00:00 | grep -E "XLAT|XLONG"
```

### 快速检查 rsl 日志

```bash
# 检查是否有崩溃
grep -i "blowing up\|cfl\|FATAL\|ERROR" rsl.error.0000

# 检查是否完成
tail -5 rsl.error.0000
# 应看到 "SUCCESS COMPLETE WRF"
```

## 来源

WRF Troubleshooting Guide, WPAgent V2 实战经验
