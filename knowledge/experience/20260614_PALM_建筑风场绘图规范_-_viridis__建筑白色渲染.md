# PALM 建筑风场绘图规范 - viridis + 建筑白色渲染

**记录时间**: 2026-06-14 21:38:49
**标签**: palm, visualization, colormap, building, plotting, standard, chengdu

# PALM 建筑风场绘图规范

## 标准绘图配置（带建筑的风速/风分量图）

### 色卡选择
- 风分量（u/v，有正负）：**viridis**（建筑区域白色）
- 其他可选：plasma, turbo, coolwarm, RdBu_r, 3gauss
- 风速（ws，只有正值）：viridis, plasma, turbo, YlOrRd

### 建筑区域渲染
- NaN/建筑区域：设值为 -99999，用 `cmap.set_bad('white')` 渲染为白色
- 正常数据范围：vmin=-2, vmax=2（对称，可根据实际数据调整）
- 这样建筑区域为白色，风速区域用 viridis 从深紫到明黄

### 代码模板
```python
import numpy as np
import matplotlib.pyplot as plt
from matplotlib import cm

# 读取数据
# u_15 = ds.u[-1, 2].values  # 最后一个时间步，15m层

# 建筑区域处理
u_plot = np.where(np.isnan(u_15), -99999, u_15)

# 色卡配置
cmap = cm.viridis.copy()
cmap.set_bad('white')  # 建筑区域白色

# 绘图
fig, ax = plt.subplots(figsize=(10, 8))
vmax = 2.0  # 根据数据调整
im = ax.imshow(u_plot, origin='lower', cmap=cmap, 
               extent=[0, 1000, 0, 1000], vmin=-vmax, vmax=vmax)
ax.set_title('U-wind at 15m AGL - 07:00 UTC  (viridis, building=white)', 
             fontsize=13, fontweight='bold')
ax.set_xlabel('X (m)', fontsize=12)
ax.set_ylabel('Y (m)', fontsize=12)
plt.colorbar(im, ax=ax, label='U (m/s)', fraction=0.046)
plt.tight_layout()
plt.savefig("output.png", dpi=150, bbox_inches='tight')
plt.close()
```

### 关键参数说明
- `origin='lower'`：PALM 网格原点在左下角
- `extent=[0, 1000, 0, 1000]`：1000m × 1000m 区域
- `vmin=-vmax, vmax=vmax`：对称色标，0值在viridis中为深紫色
- `set_bad('white')`：缺失值（建筑区域）渲染为白色
- `dpi=150`：高清输出
- `bbox_inches='tight'`：裁剪空白

### 变量速查
| 变量 | 含义 | 推荐色卡 | 范围 |
|------|------|---------|------|
| u | x方向风速 | viridis | -2~2 m/s |
| v | y方向风速 | viridis | -2~2 m/s |
| w | 垂直风速 | coolwarm/RdBu_r | -1~1 m/s |
| theta | 位温 | RdYlBu_r/inferno | 280~310K |
| ws | 风速 | viridis/plasma/turbo | 0~3 m/s |