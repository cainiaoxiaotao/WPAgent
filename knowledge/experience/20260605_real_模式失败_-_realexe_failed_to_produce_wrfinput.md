# real 模式失败 - real.exe failed to produce wrfinput

**记录时间**: 2026-06-05 10:12:26
**标签**: real模式, wrfinput, WPS, GRIB2, 数据路径

问题：运行 real 模式时，WRF real.exe 无法生成 wrfinput 文件。
可能原因：
1. WPS 预处理阶段（geogrid/ungrib/metgrid）未能成功生成 met_em 文件
2. GRIB2 数据需要正确的 VTable 才能被 ungrib 解码
3. 数据路径配置不正确
4. namelist.wps 中的投影参数与数据不匹配

需要用户确认：
- 数据路径是否正确
- 数据格式（GRIB2 还是已处理的中间格式）
- 服务器上是否有 VTable 配置
- 数据文件的实际名称和时间范围