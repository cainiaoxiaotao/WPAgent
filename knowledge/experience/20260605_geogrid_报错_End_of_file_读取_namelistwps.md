# geogrid 报错 End of file 读取 namelist.wps

**记录时间**: 2026-06-05 14:56:49
**标签**: geogrid, namelist.wps, End of file

geogrid 报 "Fortran runtime error: End of file" 读取 namelist.wps。
可能原因：namelist.wps 文件不完整或格式错误，缺少 &geogrid 等必要段落。
需检查生成的 namelist.wps 内容是否完整。