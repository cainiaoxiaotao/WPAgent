# 成都4层嵌套WRF+CDWL雷达FDDA - 关键配置与修复经验

**记录时间**: 2026-06-17 14:01:37
**标签**: WRF, chengdu, 4-nest, CDWL, radar, FDDA, namelist, OBS, fix

## 成都4层嵌套WRF模拟 + CDWL雷达FDDA (2026-05-22)

### 模拟配置
- 区域：成都中心 (30.57°N, 104.07°E)
- 嵌套：4层 27-9-3-1km（d01:59x49, d02:70x55, d03:61x46, d04:46x46）
- 时间：2026-05-22 12:00~15:00 UTC（成都20:00~23:00 LST，夜间稳定边界层）
- 物理：Thompson(mp=6) + KF(cu=1,1,0,0) + MYJ(bl=1,sfclay=1) + Noah(sf=2) + RRTMG(ra=4) + BEP urban(d04)
- FDDA：d04风场同化，obs_nudge_opt=[0,0,0,1], obs_nudge_wind=[0,0,0,1], obs_coef_wind=0.0006
- 当时记录为 `auxinput11_interval=1800s`，该写法混淆了参数名和单位，不应复用。若值表示秒，应使用目标版本支持的 `auxinput11_interval_s`；`auxinput11_interval` 不能直接接收带“秒”含义的 1800

### 关键修复记录
1. OBS文件高度基准：CDWL雷达原始数据中FM值为AGL，pressure_interp模块需要MSL高度。需将每个数据行的第一个FM值（高度）加上站点海拔(819.8m)转换为MSL。
2. 固定宽度格式：little_r格式是固定列宽的，修改FM字段时必须保持总长度不变。FM 0.0(11chars)→FM 819.8需要减少前导空格以保持宽度。
3. obs_rinsig是WRF标量参数（非数组），不能写成"0.2,0.2,0.2,0.2,"；官方详细指南指出当前实现并不使用该参数，不能把它作为有效垂直同化调优项。
4. e_vert必须是数组格式"45,45,45,45,"不能是标量。

### 注意事项
- CDWL站址：(30.540155°N, 104.314474°E, 819.8m)
- 夜间稳定边界层温度递减率约3.7K/km（低于标准大气6.5K/km）
- 标准 WRF 4.7.1 文档支持 obs_ipf_in4dob/obs_ipf_errob/obs_ipf_nudob，但定制构建可能不同，必须以目标服务器实际解析结果为准
