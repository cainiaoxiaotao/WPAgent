# 域和网格参数

## 关键参数说明

### max_dom
最大域数。namelist 中所有数组参数的列数由本参数决定。
```
max_dom = 4   →  所有域参数要有 4 列
```

### dx / dy
网格分辨率，单位米。第一域为外层网格，内层 = 外层 / parent_grid_ratio。
```
dx = 27000, 9000, 3000, 1000
parent_grid_ratio = 1, 3, 3, 3
```

### e_we / e_sn
每个域的网格点数（含边界区）。
要求：嵌套域的边界必须位于父域的内网格区内。

### e_vert
垂直层数。所有域通常一致。
推荐：40-60 层。45 层是常见值。

### parent_grid_ratio
父域与子域的分辨率比。常用值：3 或 5。
注意：!所有 child 的 ratio 必须整除父域的 dx。

### i_parent_start / j_parent_start
嵌套域的左下角在父域网格中的位置（从 1 开始计数）。

### p_top_requested
模式层顶压力（Pa）。推荐 5000 Pa。

### time_step
时间步长（秒）。稳定性经验公式：
```
time_step ≤ 6 × dx(km)   （对于非静力平衡）
例如 dx=27km → time_step ≤ 162s
     dx=9km  → time_step ≤ 54s
     dx=3km  → time_step ≤ 18s
```
CFL 违例时建议 time_step × 0.7。

## 嵌套规则

1. 每个子域的 parent_id 指向父域编号
2. grid_id 从外层到内层依次递增
3. 子域网格边界不能超出父域范围
4. feedback=1 时，子域结果反馈到父域

## 嵌套硬约束

网格划分必须通过程序化校验，不可仅凭经验判断。详见：

- [嵌套硬约束](../constraints/nesting.md) — `(e_we-1)%ratio==0`, 边界检查等不可违反的规则
- 在运行 WRF 前必须调用 `validate_namelist_config` 工具进行校验

## 来源

WRF Namelist Best Practices
