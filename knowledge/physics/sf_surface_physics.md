# 陆面过程 (LSM) 方案

## 概述

LSM 控制地表能量平衡：感热/潜热通量分配、地表温度、土壤湿度等。

## 可选方案

| 编号 | 名称 | 特点 | 适用 |
|------|------|------|------|
| 1 | Thermal Diffusion | 简单 5 层热扩散，无植被/水文 | 极简方案，裸土 |
| 2 | Noah LSM | 4 层土壤温湿 + 植被过程 | **默认推荐** |
| 3 | Pleim-Xiu | 2 层 + 湿度 nudging | 空气质量研究 |
| 4 | Noah-MP | 多参数化选项，Noah 增强版 | 研究用途 |
| 5 | CLM4 | 社区陆面模型 | 耦合研究 |

## 选择建议

- **通用业务**: Noah LSM (2) — 温湿表现均衡
- **T2 冷偏差**: 1→2 (Noah 通过植被蒸腾增加地表加热)
- **T2 暖偏差**: 2→1 (Thermal Diffusion 没有植被反馈，更简单)
- **高分辨率城市**: Noah LSM (2) + sf_urban_physics

## 来源

WRF Namelist Best Practices / WRF Physics Guide
