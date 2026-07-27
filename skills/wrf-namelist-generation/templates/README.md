# 官方 Namelist 模板

本目录只保存按官方版本固定的默认模板和参数示例。它们用于确认文件结构、参数名称和版本基线，不代表当前服务器配置，也不代表任何 SimulationCase 已成功运行。

## WPS

- [namelist.wps.wps-4.6.0-default](wps/namelist.wps.wps-4.6.0-default)：WPS v4.6.0 官方默认 `namelist.wps`，生成新配置时的结构基线。来源：[wrf-model/WPS v4.6.0](https://github.com/wrf-model/WPS/blob/v4.6.0/namelist.wps)。
- [namelist.wps.wps-4.6.0-all-options](wps/namelist.wps.wps-4.6.0-all-options)：WPS v4.6.0 官方全参数示例，只用于查找候选参数，禁止整份直接作为运行配置。来源：[wrf-model/WPS v4.6.0](https://github.com/wrf-model/WPS/blob/v4.6.0/namelist.wps.all_options)。

## WRF

- [namelist.input.wrf-4.7.1-em-real-default](wrf/namelist.input.wrf-4.7.1-em-real-default)：WRF v4.7.1 `em_real` 官方默认 `namelist.input`，生成新配置时的结构基线。来源：[wrf-model/WRF v4.7.1](https://github.com/wrf-model/WRF/blob/v4.7.1/test/em_real/namelist.input)。
- [examples.namelist.wrf-4.7.1](wrf/examples.namelist.wrf-4.7.1)：WRF v4.7.1 官方运行参数示例集合，只用于查询候选参数和模式片段，禁止整份复制。来源：[wrf-model/WRF v4.7.1](https://github.com/wrf-model/WRF/blob/v4.7.1/test/em_real/examples.namelist)。

## 使用规则

1. 先确认目标服务器版本；版本一致时可直接作为结构基线，版本不一致时必须查目标版本官方资料。
2. 运行成功案例应保存在 SimulationCase／ConfigVersion／Artifact 或知识库中，不复制到本目录。
3. 最终配置只保留当前任务需要且已确认有效的参数。
