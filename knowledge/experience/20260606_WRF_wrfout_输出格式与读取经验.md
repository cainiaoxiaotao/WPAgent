# WRF wrfout 输出格式与读取经验

**记录时间**: 2026-06-06 17:42:45
**标签**: WRF, io_form_history, netCDF, wrfout, e_vert, 后台运行, screen

# WRF wrfout 输出格式与读取经验

## 问题
- io_form_history=1 输出二进制格式，xarray/netCDF4 无法读取
- io_form_history=2 输出 netCDF 格式，可被 xarray/netCDF4 正常读取

## 解决方案
namelist.input 中设置：
- io_form_history = 2 (netCDF格式)
- io_form_restart = 2
- io_form_input = 2
- io_form_boundary = 2

## e_vert 参数写法
e_vert 在 4 层嵌套配置中需要写成数组形式：
- 正确: `e_vert = 45, 45, 45, 45,`
- 错误: `e_vert = 45,` (单值可能导致 real.exe 报错 "e_vert differs on grid ids")

## 后台运行
使用 screen 在远程服务器上后台运行 WRF 更可靠：
screen -dmS wrf bash -c 'export LD_LIBRARY_PATH=... && mpirun -np 4 ./wrf.exe'