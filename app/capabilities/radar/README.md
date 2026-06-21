# radar Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装 CDWL 激光雷达数据处理能力：

- 雷达数据源注册（目录验证、站址信息解析）
- 雷达 CSV 转换为风廓线中间格式
- OBS_DOMAIN 生成（风廓线 + met_em 气压插值）
- 雷达数据用于 FDDA 同化和独立验证

## 预计依赖

- `app/data_sources/handlers/radar/` — 雷达数据处理模块
- `config/sources/radar/cdwl.yaml` — 雷达数据源配置

## 预计对应 @tool

- `register_radar_source`
- `convert_radar_to_obs`
- `prepare_radar_obsgrid`
