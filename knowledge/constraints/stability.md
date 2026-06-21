# 时间步长与稳定性约束

违反以下规则会触发 CFL 违例，模型崩溃。

## 规则 1：time_step 上限公式

```
time_step <= 6 × dx_km     （非静力平衡，通用场景）
time_step <= 4 × dx_km     （复杂地形、高垂直层数）
```

| dx | 通用上限 (6×) | 保守上限 (4×) |
|:--:|:-------------:|:-------------:|
| 27 km | 162 s | 108 s |
| 9 km | 54 s | 36 s |
| 3 km | 18 s | 12 s |
| 1 km | 6 s | 4 s |

**注意**: time_step 是 d01 的值。子域的时间步长由 `parent_time_step_ratio` 控制：
```
默认：parent_time_step_ratio = parent_grid_ratio
d02 实际步长 = time_step / parent_time_step_ratio(2)
```

**来源**: [NCAR Adaptive Time-step Documentation](https://www2.mmm.ucar.edu/wrf/wrf_tutorial/adaptive_time_step.html), [WRF Namelist Best Practices](https://waipangsze.github.io/2023/04/30/WRF_namelist_input_Best_Practices/)

## 规则 2：adaptive time step 参数

推荐启用自适应步长（WRF v3.9+）：

```
use_adaptive_time_step = .true.
starting_time_step     = 6 × dx_km
min_time_step          = 3 × dx_km
max_time_step          = 8 × dx_km
target_cfl             = 1.2   (水平)
target_hcfl            = 0.84  (垂直)
```

**来源**: [NCAR Adaptive Time-step Page](https://www2.mmm.ucar.edu/wrf/wrf_tutorial/adaptive_time_step.html)

## 规则 3：CFL 违例处理

当 CFL 违例出现时，日志会显示：
```
X points exceeded cfl=2 in domain N at time T
MAX AT i,j,k: a b c  cfl,w,d(eta)= VALUE
```

处理步骤（按优先级）：
1. 降低 `time_step`（降 30%：`time_step × 0.7`）
2. 启用 `w_damping = 1`（`&dynamics`）
3. 增大 `epssm = 0.3~0.9`（`&dynamics`）
4. 检查输入数据质量（尤其是地形区域）
5. 启用 `smooth_cg_topo = .true.`（`&domains`）

**来源**: [WRF ARW User's Guide §5](https://manualzilla.com/doc/5790424/wrf-arw-user-s-guide---university-corporation-for-atmosph...?page=111), [NCAR WRF Forum](https://forum.mmm.ucar.edu/threads/model-numerically-stability-depending-on-number-of-processors.10273/)

## 规则 4：输出间隔与 time_step 的关系

```
history_interval % (time_step / 60) == 0
```

即输出间隔（分钟）必须能被 time_step（秒）/60 整除，否则输出时间不均匀。

## 规则 5：垂直层推荐

```
e_vert = 40~60
```

| 场景 | 推荐层数 |
|:----:|:--------:|
| 通用 | 45 |
| 高精度边界层 | 55~60 |
| 快速测试 | 35 |
