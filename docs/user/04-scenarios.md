# 典型场景

> 本文档列举 WPAgent 的典型使用场景和输入示例。

---

## WRF 模拟

### 场景 1：完整 WRF 模拟

**输入**：
```
成都区域 4层嵌套 WRF 模拟，中心 30.5°N 104.0°E，
最内层 1km 分辨率，模拟 2025-01-08 00:00 开始，跑 3 小时
```

**Agent 执行流程**：
1. `decompose_task` — 创建 10 步 full 计划
2. `check_remote_env` — 检查远程服务器就绪
3. `query_knowledge` — 查询成都区域推荐参数
4. `generate_namelist` — 生成 namelist 配置
5. `run_wrf` — 执行 WPS + WRF
6. `extract_metrics` — 提取结果指标
7. `check_guard` — 护栏检查
8. `generate_plots` — 生成图表

### 场景 2：修正参数后重跑

**输入**：
```
刚才的 d04 出现了 CFL 不稳定，把 time_step 减小到 30 秒重跑
```

**Agent 行为**：
- 自动匹配 `rerun` 模板（8 步）
- 调整 time_step 参数
- 跳过 WPS，直接运行 WRF（mode="reuse"）

### 场景 3：仅分析已有结果

**输入**：
```
分析最近一次 trial 的结果，提取 2m 温度并画图
```

**Agent 行为**：
- 匹配 `analyze` 模板（5 步）
- 定位最近的 trial 目录
- 提取指标 → 生成图表

### 场景 4：检查远程环境

**输入**：
```
检查一下远程服务器 WRF 环境是否正常
```

**Agent 行为**：
- 匹配 `check` 模板（1 步）
- 运行 `check_remote_env` 工具

### 场景 5：需求问询

**输入**：
```
我想做个成都区域的 WRF 模拟，需要准备哪些数据？
```

**Agent 行为**：
- 判断为提问 → 问答模式
- 不调工具，直接基于知识库回答

---

## PALM 大涡模拟

### 场景 6：PALMPY 预处理

**输入**：
```
对成都 1km 域做 PALMPY 静态数据生成
```

**Agent 执行流程**：
1. `decompose_task` — 创建 palmpy 计划
2. 准备 PALMPY 配置
3. 上传 DEM 和土地利用数据
4. 执行 PALMPY 远程运行
5. 下载生成的 static 文件

### 场景 7：完整 PALM 模拟

**输入**：
```
在刚才的 WRF 结果基础上，对 d04 域做 WRF4PALM 转换，然后跑 PALM
```

**Agent 执行流程**：
1. 选择最新的 WRF trial
2. 执行 WRF4PALM 转换
3. 配置 PALM 参数
4. 运行 PALM 模拟
5. 下载结果

---

## 知识问答

### 场景 8：查询物理方案

**输入**：
```
YSU 和 MYJ 边界层方案有什么区别？我该在什么场景下用哪个？
```

**Agent 行为**：
- 问答模式（qa）
- 查询 knowledge/physics/ 中的相关资料
- 基于知识库内容回答

### 场景 9：错误诊断

**输入**：
```
real.exe 报错了，提示我检查 namelist 中的 eta_levels
```

**Agent 行为**：
- 问答模式
- 查询 knowledge/troubleshooting/
- 提供针对性的排查建议
