# io_form 参数说明

## 参数列表

| 参数名 | 位置 | 控制对象 |
|--------|------|---------|
| io_form_history | &time_control | wrfout 输出格式 |
| io_form_restart | &time_control | restart 文件格式 |
| io_form_input | &time_control | wrfinput/wrfbdy 输入格式 |
| io_form_boundary | &time_control | 边界文件格式 |

## 可选值

| 值 | 格式 | 说明 |
|----|------|------|
| 1 | netCDF (classic) | 最兼容，文件小，无压缩 |
| 2 | netCDF-4 (HDF5) | 推荐。支持压缩，支持大文件 |
| 5 | GRIB2 | 用于输出到 GRIB 格式 |

## 选择策略

### io_form=1 (classic netCDF)
- 所有系统都能读
- 但 netCDF 库必须支持 classic 格式
- 不支持 compression/shuffle

### io_form=2 (HDF5/netCDF-4)
- **推荐使用**
- 需要 netCDF-C 在编译时启用 HDF5 支持
- WRF 运行期间文件被写锁定，读取前需要 cp /tmp

## 注意事项

1. **文件锁定**: io_form=2 时 WRF 写锁定 wrfout 文件。读取前必须：
   ```bash
   cp wrfout_d01_* /tmp/wrfout_d01_read.nc
   # 然后读取 /tmp/wrfout_d01_read.nc
   ```

2. **HDF5 版本匹配**: 如果系统 netCDF/HDF5 与 WRF 编译所用的版本不一致，
   可能出现"Unknown file format"或"HDF error"。

3. **io_form_input**: 设为 2 时 real.exe 输出 HDF5 格式的 wrfinput，
   wrf.exe 自动检测格式并读取。

## 来源

WRF Namelist Best Practices, WPAgent V2 实战经验
