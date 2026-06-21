# 成都 4 层嵌套 WRF 模拟 (CDWL 雷达 FDDA) - 关键配置经验

**记录时间**: 2026-06-16 13:12:56
**标签**: WRF, chengdu, 4-nest, CDWL, radar, FDDA, namelist, version-4.7.1

成都区域 4 层嵌套 WRF 4.7.1 模拟经验总结：

1. 嵌套配置：4 层 27-9-3-1km，中心 30.54°N/104.31°E，网格 d01=82×82,d02=64×64,d03=58×58,d04=46×46
2. 物理方案：Thompson(mp=8) + Kain-Fritsch(cu=1/1/0/0) + RRTMG(ra=4) + MYJ(bl=2,sfclay=2) + Noah(sf_surface=2)
3. 关键修复：
   - e_vert 必须用数组格式 "45, 45, 45, 45," 不能是标量
   - damp_opt 是标量 integer（Registry 定义），不能写数组
   - base_temp = 290.0 格式正确
   - namelist 文件必须用 LF（Unix）换行符，不能用 CRLF
   - fdda 部分中 obs_ipf_in4dob/obs_ipf_errob/obs_ipf_nudob 在 WRF 4.7.1 中可能不支持
4. CDWL 雷达：PPI 扇区扫描（6°仰角），OBS 最大高度设为 3000m 时可能超出 met_em 范围
5. 模拟时段：2026-05-22 12:00-15:00 UTC，成都当地 20:00-23:00，属夜间稳定边界层