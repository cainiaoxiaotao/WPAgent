# 输出样式设计

## 会话开始

```
┌─ WPAgent ─────────────────────────────────────────────┐
│                                                        │
│  WPAgent — AI 驱动的 WRF/PALM 气象模拟智能体           │
│                                                        │
│  · 自然语言描述需求，自动拆解为执行步骤                 │
│  · 智能生成 namelist 配置，支持多层嵌套网格             │
│  · 自动管理远程服务器：数据上传、WPS/WRF 运行、结果下载 │
│  · 知识库辅助决策 + 自动错误诊断与修复                   │
│                                                        │
└────────────────────────────────────────────────────────┘
```

## 会话结束

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  会话结束（耗时 125s）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

## 系统信息

```
  ℹ 上下文已注入（用于保持对话连续性）
  ℹ 无活跃上下文可注入
  ⚠ 上下文压缩失败: ...
  ⚠ API 超时，第 1 次重试...
  ✘ API 错误，重试耗尽: ...
```

## 规划/步骤

创建计划（含步骤列表）：
```
    📋 分解任务
       计划已创建，共 10 步
       1. 预检远程环境
       2. 检查数据源
       3. 生成 namelist
       4. 校验 namelist 配置
       5. 运行 WRF 模拟
       6. 验证 WRF 输出
       7. 提取指标
       8. 护栏检查
       9. 需求检查
       10. 生成图表
       ✔ 完成（耗时 0.5s）
```

步骤状态变化：
```
  ✔ 1/10  预检远程环境
  ⏳ 2/10  检查数据源...
  ✔ 3/10  生成 namelist
  ✗ 4/10  校验 namelist — 嵌套比例超限
```

回顾反思：
```
    📋 回顾计划
       计划完成：8/10 步成功，2 步失败
       反思：d02 的 e_we 设置过小导致 CFL 问题，已记录经验
       ✔ 完成（耗时 0.3s）
```

## 工具调用通用格式

```
    ⠋ 🔧 工具名              
           详细步骤 1...     
           详细步骤 2...
    ● 🔧 工具名              
           关键结果 1
           关键结果 2
           ✔ 完成（耗时 X.Xs）      
```

```
    ● 🔧 工具名             
           错误信息
           ✗ 失败（耗时 X.Xs）     
```

## 工具清单

### 1. 预检远程环境（check_remote_env）

```
    ⠋ 🔧 预检远程环境
             连接远程服务器...
             ERA5 数据检查中...
             VTable 检查中...
             WPS/WRF 可执行文件检查中...
             磁盘空间检查中...
    ● 🔧 预检远程环境
             ERA5 数据已就绪（2 个文件，169M，1h 间隔，136 层）
             VTable 已链接至 GFS 数据表
             WPS 可执行文件已就绪（3/3）
             WRF 可执行文件已就绪（2/2）
             磁盘剩余 42G，满足运行需求
             ✔ 完成（耗时 2.1s）
```

失败（SSH 断开）：
```
    ● 🔧 预检远程环境
             SSH 连接失败：wrf-server 无响应
             ✗ 失败（耗时 0.8s）
```

---

### 2. 查询知识库（query_knowledge）

```
    ⠋ 🔧 查询知识库
             主题：namelist.wps
    ● 🔧 查询知识库
             找到 1 篇相关文档
             namelist.wps 参数说明
             来源：knowledge/namelist/namelist.wps.md
             ✔ 完成（耗时 0.3s）
```

未找到：
```
    ● 🔧 查询知识库
             未找到主题 "namelist.wps" 的相关知识
             可用主题：namelist, physics, io, troubleshooting
             ✗ 完成（耗时 0.2s）
```

---

### 3. 搜索知识库（search_knowledge）

```
    ⠋ 🔧 搜索知识库
             关键词：dx
    ● 🔧 搜索知识库
             找到 3 条结果
             1. namelist 参数 - dx 设置
             2. 嵌套网格 - 网格比例
             3. 稳定性约束 - 时间步长
             ✔ 完成（耗时 0.3s）
```

---

### 4. 写入经验（write_experience）

```
    ⠋ 🔧 写入经验
             标题：WRF 模拟 CFL 错误解决方案
    ● 🔧 写入经验
             标签：CFL, time_step, 嵌套网格
             摘要：减小 time_step 从 180 到 120，增加 d02 的 e_we
             路径：knowledge/experience/20260606_wrf_调试.md
             ✔ 完成（耗时 0.5s）
```

---

### 5. 列出知识库（list_knowledge）

```
    ⠋ 🔧 列出知识库
             分类：namelist
    ● 🔧 列出知识库
             知识库共 21 篇文档
             分类：namelist（6 篇）, physics（5 篇）, troubleshooting（8 篇）, experience（2 篇）
             ✔ 完成（耗时 0.2s）
```

---

### 6. 检查数据源（check_data_source）

```
    ⠋ 🔧 检查数据源
             数据类型：ERA5
             检查远程服务器...
    ● 🔧 检查数据源
             ERA5 数据已就绪
             远程路径：/home/.../ERA5/（2 个文件）
             无需上传
             ✔ 完成（耗时 0.5s）
```

需上传：
```
    ● 🔧 检查数据源
             ERA5 数据需要上传
             远程无数据，本地 data/ERA5 有 2 个文件
             待上传：3d_20250108.grib（154M）
             ✔ 完成（需处理）
```

数据缺失：
```
    ● 🔧 检查数据源
             ERA5 数据缺失
             远程和本地均未找到
             请手动下载后放到 data/ERA5/
             ✗ 完成（耗时 0.3s）
```

---

### 7. 上传数据（upload_data）

```
    ⠋ 🔧 上传数据
             数据类型：ERA5
             正在上传 2 个文件到远程服务器...
    ● 🔧 上传数据
             上传完成：2 / 2 个文件
             总大小：169M
             远程路径：/home/zuofengtao/Build_WRF/data/ERA5/
             ✔ 完成（耗时 45.3s）
```

失败：
```
    ● 🔧 上传数据
             上传失败：SSH 连接断开
             已上传：1 / 2 个文件
             ✗ 失败（耗时 12.5s）
```

---

### 8. 生成 namelist（generate_namelist）

```
    ⠋ 🔧 生成 namelist
             参数：max_dom=4, dx=27000, run_hours=3
             写入 namelist.input...
             写入 namelist.wps...
    ● 🔧 生成 namelist
             配置文件：config/trial_001/
             ├ namelist.input ✓
             └ namelist.wps ✓
             分辨率：d01(27km), d02(9km), d03(3km), d04(1km)
             网格数：d01(74×50), d02(85×70), d03(100×85), d04(112×97)
             时间：2025-01-08 00:00 ~ 03:00（3h）
             ✔ 完成（耗时 1.5s）
```

失败（缺少参数）：
```
    ● 🔧 生成 namelist
             缺少必填参数：start_year, end_year
             ✗ 失败（耗时 0.1s）
```

---

### 9. 校验 namelist 配置（validate_namelist_config）

```
    ⠋ 🔧 校验 namelist 配置
             1/8  嵌套比例奇偶性...
             2/8  网格对齐检查...
             3/8  嵌套边界检查...
             4/8  嵌套边距推荐检查...
             5/8  CFL 稳定性...
             6/8  PBL-SFCLAY 配对...
             7/8  积云参数化适用范围...
             8/8  城市物理方案...
    ● 🔧 校验 namelist 配置
             ✓ 嵌套比例奇偶性（parent_grid_ratio 均为奇数）
             ✓ 网格对齐 [d01~d04]（(e_we-1)%ratio==0, (e_sn-1)%ratio==0）
             ✓ 嵌套边界 [d02~d04]（未超出父域）
             ✓ 嵌套边距 [d02~d04]（距父域边界 ≥4 网格）
             ✓ CFL 稳定性（time_step=120s ≤ 6×27km）
             ✓ PBL-SFCLAY 配对 [d01~d04]（bl_pbl_physics=2, sf_sfclay_physics=2）
             ✓ 积云参数化 [d01~d04]（d03/d04 dx<5km, cu_physics=0）
             ✓ 城市物理方案 [d01~d04]（sf_urban_physics=0）
             ✔ 完成（耗时 0.3s）
```

有警告：
```
    ● 🔧 校验 namelist 配置
             ✓ 嵌套比例奇偶性
             ✓ 网格对齐 [d01~d04]
             ✓ 嵌套边界 [d02~d04]
             ⚠ 嵌套边距 [d02]（i_parent_start=2<5, 距西边界太近）
             ✓ CFL 稳定性
             ✓ PBL-SFCLAY 配对 [d01~d04]
             ⚠ 积云参数化 [d04]（cu_physics=1 但 dx=1km<5km）
             ✓ 城市物理方案 [d01~d04]
             ✔ 完成（耗时 0.3s）
```

有错误：
```
    ● 🔧 校验 namelist 配置
             ✓ 嵌套比例奇偶性
             ✗ 网格对齐 [d02]（(e_we-1)%3=0, 违反嵌套对齐规则）
             ✓ 嵌套边界 [d02~d04]
             ✓ 嵌套边距
             ✓ CFL 稳定性
             ✗ PBL-SFCLAY 配对 [d03]（bl_pbl_physics=2 与 sf_sfclay_physics=1 不配对）
             ✓ 积云参数化
             ✓ 城市物理方案
             ✗ 失败（耗时 0.3s）
```

---

### 10. 应用参数修改（apply_changes）

```
    ⠋ 🔧 应用参数修改
             修改参数：dx, e_we
    ● 🔧 应用参数修改
             2 项修改已应用
             dx = [30000, 30000, 30000, 30000]  （原来）
             dx = [27000, 9000, 3000, 1000]     （修改）
             e_we = 74                          （原来）
             e_we = 100                         （修改）
             ✔ 完成（耗时 0.2s）
```

被拒绝：
```
    ● 🔧 应用参数修改
             修改被拒绝：2 个错误
             ✗ max_dom 不可修改（需重新生成 namelist）
             ✗ d03: bl_pbl_physics 与 sf_sfclay_physics 不配对
             ✗ 失败（耗时 0.2s）
```

---

### 11. 运行 WRF 模拟（run_wrf）

```
    ⠋ 🔧 运行 WRF 模拟
             Trial：trial_001
             1/5  geogrid.exe...
             2/5  ungrib.exe...
             3/5  metgrid.exe...
             4/5  real.exe...
             5/5  wrf.exe...
    ● 🔧 运行 WRF 模拟
             geogrid.exe ✓
             ungrib.exe ✓
             metgrid.exe ✓
             real.exe ✓
             wrf.exe ✓
             输出：d01 ✓ | d02 ✓ | d03 ✓ | d04 ✓（共 4 个 wrfout）
             ✔ 完成（耗时 861s）
```

失败：
```
    ● 🔧 运行 WRF 模拟
             geogrid.exe ✓
             ungrib.exe ✓
             metgrid.exe ✓
             real.exe ✓
             ✗ wrf.exe MPI 异常退出（exit code 139）
             ✗ 失败（耗时 45s）
```

---

### 12. 检查 WRF 作业状态（check_wrf_job）

```
    ⠋ 🔧 检查 WRF 作业状态
             检查远程 wrfout 输出...
    ● 🔧 检查 WRF 作业状态
             作业正在运行（已运行 120s）
             当前模拟时间：2025-01-08 02:59:36（domain 3）
             目标结束时间：2025-01-08 03:00:00
             已生成 wrfout：
             wrfout_d01_2025-01-08_00:00:00
             wrfout_d02_2025-01-08_00:00:00
             ✔ 完成（耗时 3.2s）
```

已完成：
```
    ● 🔧 检查 WRF 作业状态
             WRF 模拟已完成
             模拟时间：2025-01-08 00:00 ~ 03:00
             wrfout_d01_2025-01-08_00:00:00
             wrfout_d02_2025-01-08_00:00:00
             wrfout_d03_2025-01-08_00:00:00
             wrfout_d04_2025-01-08_00:00:00
             ✔ 完成（耗时 3.2s）
```

---

### 13. 下载 Trial（download_trial）

```
    ⠋ 🔧 下载 Trial
             Trial：trial_001
             远程打包 15 个文件...
             正在下载（45MB）...
    ● 🔧 下载 Trial
             下载完成：15 个文件，45MB
             路径：data/trials/chengdu_20250108/trial_001/
             wrfout_d01_2025-01-08_00:00:00
             wrfout_d02_2025-01-08_00:00:00
             wrfout_d03_2025-01-08_00:00:00
             wrfout_d04_2025-01-08_00:00:00
             namelist.input
             namelist.wps
             rsl.error.0000
             rsl.out.0000
             ✔ 完成（耗时 12.3s）
```

失败：
```
    ● 🔧 下载 Trial
             远程 trial 目录不存在：/home/.../WRF/test/em_real/trial_001/
             ✗ 失败（耗时 0.5s）
```

---

### 14. 提取指标（extract_metrics）

```
    ⠋ 🔧 提取指标
             d01：wrfout_d01_2025-01-08_00:00:00
             读取温度 T2...
             读取风速 U10, V10...
             读取气压 PSFC...
             读取湿度 Q2...
             读取廓线 T, U, V, W, QVAPOR...
             d02：wrfout_d02_2025-01-08_00:00:00
             ...
    ● 🔧 提取指标
             d01（74×50 网格，24 时间步）
               T2：275.3 ~ 289.1K（均值 282.5K）
               WSPD10：1.2 ~ 4.5 m/s（均值 3.2 m/s）
               PSFC：1012 ~ 1024 hPa（均值 1018 hPa）
               Q2：0.003 ~ 0.008 kg/kg
               廓线（中心点，26 层）：T 282.5K, U 3.2m/s, V 1.8m/s
             d02（85×70 网格，24 时间步）
               T2：278.1 ~ 287.3K（均值 282.8K）
               WSPD10：0.8 ~ 3.2 m/s
               PSFC：1015 ~ 1022 hPa
             d03（100×85 网格，24 时间步）
               T2：274.2 ~ 285.1K（均值 279.5K）
               WSPD10：0.5 ~ 2.8 m/s
             d04（112×97 网格，24 时间步）
               T2：286.2 ~ 292.1K（均值 289.5K）
               WSPD10：1.5 ~ 5.2 m/s
             WRF 日志：CFL 警告 0 次，无致命错误
             ✔ 完成（耗时 5.2s）
```

---

### 15. 验证 WRF 输出（validate_wrf）

```
    ⠋ 🔧 验证 WRF 输出
             检查 d01...
             检查 d02...
             检查 d03...
             检查 d04...
    ● 🔧 验证 WRF 输出
             d01：wrfout_d01_2025-01-08_00:00:00（340MB）
             d02：wrfout_d02_2025-01-08_00:00:00（280MB）
             d03：wrfout_d03_2025-01-08_00:00:00（210MB）
             d04：wrfout_d04_2025-01-08_00:00:00（150MB）
             所有 4 个域均存在且可读
             ✔ 完成（耗时 1.8s）
```

失败：
```
    ● 🔧 验证 WRF 输出
             d01：wrfout_d01_2025-01-08_00:00:00（340MB）
             d02：文件缺失
             d03：文件缺失
             d04：wrfout_d04_2025-01-08_00:00:00（150MB）
             d02, d03 输出缺失
             ✗ 失败（耗时 0.5s）
```

---

### 16. 检查 wrfout（inspect_wrfout）

```
    ⠋ 🔧 检查 wrfout
             正在解析 wrfout_d01...
    ● 🔧 检查 wrfout
             文件：wrfout_d01_2025-01-08_00:00:00（340MB）
             维度：
               Time(24), south_north(50), west_east(74), bottom_top(26)
             地面变量（8）：
               T2(2m温度), Q2(2m湿度), U10(10m风速U), V10(10m风速V),
               PSFC(地面气压), RAINC(累积对流雨), RAINNC(非对流雨), TSK(地表温度)
             通量变量（4）：
               HFX(感热通量), LH(潜热通量), PBLH(边界层高度), FLAG
             经纬度范围：
               lat: 30.50 ~ 31.20°N, lon: 103.80 ~ 104.50°E
             ✔ 完成（耗时 2.5s）
```

---

### 17. 护栏检查（check_guard）

```
    ⠋ 🔧 护栏检查
             检查 WRF 完成状态...
             检查 NaN...
             检查 CFL...
             检查物理范围...
             检查域可读性...
             检查温度偏差...
    ● 🔧 护栏检查
             ✓ WRF 模拟成功完成
             ✓ NaN 检查通过（无 NaN 值）
             ✓ CFL 检查通过（0 次警告）
             ✓ 物理范围 [d01~d04]：T2 在合理范围内（150K~360K）
             ✓ 域可读性 [d01~d04]：所有 wrfout 可读
             ✓ 温度偏差 [d01~d04]：T2 均值与参考值偏差 < 10K
             ✔ 完成（耗时 0.5s）
```

有异常：
```
    ● 🔧 护栏检查
             ✓ WRF 模拟成功完成
             ✓ NaN 检查通过
             ✗ CFL 检查失败：检测到 3 次 CFL 警告
               自动修复：time_step 180 → 120
             ✓ 物理范围
             ✓ 域可读性
             ✓ 温度偏差
             ✗ 失败（耗时 0.5s）
```

---

### 18. 需求检查（check_requirement）

```
    ⠋ 🔧 需求检查
             需求：4 层嵌套，T2 期望 275~295K
             检查域存在...
             检查域可读性...
             检查 T2 范围...
    ● 🔧 需求检查
             需求通过：全部 3 项检查满足
             ✓ 域存在 [d01~d04]：4/4
             ✓ 域可读 [d01~d04]：所有 wrfout 可读
             ✓ T2 范围 [d01~d04]：T2 均值在 275~295K 内
             ✔ 完成（耗时 0.5s）
```

失败：
```
    ● 🔧 需求检查
             需求未通过：1 项检查失败
             ✓ 域存在 [d01~d04]：4/4
             ✗ 域可读 [d02]：wrfout 不可读
             ✓ T2 范围 [d01~d04]
             ✗ 失败（耗时 0.5s）
```

---

### 19. 生成图表（generate_plots）

```
    ⠋ 🔧 生成图表
             域：d01
             生成 T2 分布图...
             生成风速矢量图...
    ● 🔧 生成图表
             已生成 2 张图表
             t2_map.png          ✓  T2 空间分布（d01）
             wind_map.png        ✓  风速矢量图（d01）
             路径：data/charts/trial_001/
             ✔ 完成（耗时 8.5s）
```

---

### 20. 列出 Trial（list_trials）

```
    ⠋ 🔧 列出 Trial
             查询远程 trial 目录...
    ● 🔧 列出 Trial
             共 3 个 Trial

             trial_001（12 文件，2.1G）
               wrfout_d01_2025-01-08_00:00:00
               wrfout_d02_2025-01-08_00:00:00
               wrfout_d03_2025-01-08_00:00:00
               wrfout_d04_2025-01-08_00:00:00
               namelist.input, rsl.error.0000, ...

             trial_002（10 文件，1.8G）
               wrfout_d01_2025-01-08_00:00:00
               wrfout_d02_2025-01-08_00:00:00
               wrfout_d03_2025-01-08_00:00:00
               namelist.input, rsl.error.0000, ...

             trial_003（14 文件，2.5G）最新
               wrfout_d01_2025-01-08_00:00:00
               wrfout_d02_2025-01-08_00:00:00
               wrfout_d03_2025-01-08_00:00:00
               wrfout_d04_2025-01-08_00:00:00
               namelist.input, rsl.error.0000, ...
             ✔ 完成（耗时 1.2s）
```

无 trial：
```
    ● 🔧 列出 Trial
             无 trial 目录
             ✔ 完成（耗时 0.5s）
```

---

### 21. 清理 Trial（cleanup_trials）

```
    ⠋ 🔧 清理 Trial
             保留最近 5 个 trial...
             待删除：trial_001 ~ trial_004（共 4 个）
    ● 🔧 清理 Trial
             已删除 4 个 trial
             释放磁盘空间：12.5G
             ✔ 完成（耗时 3.2s）
```

dry-run 模式：
```
    ● 🔧 清理 Trial
             模拟运行，未实际删除
             可删除：trial_001 ~ trial_004（12.5G）
             ✔ 完成（耗时 0.5s）
```

---

### 22. 诊断 rsl 日志（diagnose_rsl_log）

```
    ⠋ 🔧 诊断 rsl 日志
             下载 rsl.error.0000...
             分析日志内容...
    ● 🔧 诊断 rsl 日志
             共 1500 行日志
             检测到 3 次 CFL 警告（domain 2）
             未检测到致命错误
             建议：减小 time_step 从 180 到 120，或增加 d02 的 e_we
             ✔ 完成（耗时 2.1s）
```

有致命错误：
```
    ● 🔧 诊断 rsl 日志
             共 1500 行日志
             ⚠ CFL 警告 3 次（domain 2）
             ✗ 分段错误 1 次（L1245: Segmentation fault）
             ✗ NetCDF 错误 2 次（L1301: NetCDF error in ext_read_io）
             建议：检查 io_form 参数，确保使用 netCDF 经典格式
             ✗ 失败（耗时 2.1s）
```

---

### 23. SSH 执行（ssh_execute）

```
    ⠋ 🔧 SSH 执行
             命令：ls -la /home/.../WRF/test/em_real/
    ● 🔧 SSH 执行
             exit code: 0
             输出：15 行
             ✔ 完成（耗时 1.5s）
```

失败：
```
    ● 🔧 SSH 执行
             命令：./wrf.exe
             exit code: 139（Segmentation Fault）
             ✗ 失败（耗时 0.5s）
```

---

### 24. 读取文件（read_file）

```
    ⠋ 🔧 读取文件
             路径：data/trials/trial_001/namelist.input
    ● 🔧 读取文件
             已读取 120 行，7.2KB
             前 5 行：&time_control, run_days, run_hours, ...
             ✔ 完成（耗时 0.1s）
```

失败：
```
    ● 🔧 读取文件
             文件不存在：configs/xxx/namelist.input
             ✗ 失败（耗时 0.1s）
```





