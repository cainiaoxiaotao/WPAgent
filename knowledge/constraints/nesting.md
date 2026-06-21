# 嵌套约束 — 硬性规则

违反以下任意一条，geogrid.exe / real.exe 报错退出，不可运行。

## 规则 1：网格尺寸必须对齐父域网格

公式：
```
(e_we - 1) % parent_grid_ratio == 0
(e_sn - 1) % parent_grid_ratio == 0
```

即 `e_we = n × ratio + 1`，`e_sn = n × ratio + 1`（n 为正整数）。

| ratio | 合法 e_we/e_sn 值 |
|:-----:|:-----------------|
| 3 | 4, 7, 10, 13, 16, 19, 22, 25, 28, 31, 34, 37, ... |
| 5 | 6, 11, 16, 21, 26, 31, 36, 41, 46, 51, 56, ... |

验证示例：
```
ratio=3, e_we=100 → (100-1)%3=99%3=0  ✅
ratio=3, e_we=30  → (30-1)%3=29%3=2   ❌ real.exe 报错
ratio=3, e_we=31  → (31-1)%3=30%3=0   ✅
ratio=3, e_we=28  → (28-1)%3=27%3=0   ✅
```

**来源**: WRF ARW User's Guide §3, [NCAR Nesting Tutorial (June 2009)](http://weather.arsc.edu/Events/WRFTutorial-June2009/WRFNesting_June2009.pdf)

## 规则 2：parent_grid_ratio 必须为奇数（real-data ARW）

```
parent_grid_ratio = 1, 3, 5  ✅
parent_grid_ratio = 2, 4     ❌ (仅 idealized + feedback=0 可用)
```

原因：Arakawa C-grid 交错网格要求子域网格点与父域网格点对齐。

**来源**: [WRF Nesting Setup & Run (NCAR, Jul 2016)](https://www2.mmm.ucar.edu/wrf/users/tutorial/presentation_pdfs/201607/nest_setup_run.pdf)

## 规则 3：嵌套域不能超出父域边界

```
i_parent_start + (e_we - 1) / ratio <= parent_e_we
j_parent_start + (e_sn - 1) / ratio <= parent_e_sn
```

验证示例（d04=31×31, ratio=3, parent d03=100×100）：
```
45 + (31-1)/3 = 45+10 = 55 <= 100  ✅
```

**来源**: WRF ARW User's Guide §3, [DeepWiki WRF Nesting](https://deepwiki.com/wrf-model/WRF/8.3-nesting)

## 规则 4：嵌套域离父域边界至少 4 个父网格

```
i_parent_start >= 5
i_parent_start + (e_we - 1) / ratio <= parent_e_we - 4
```

推荐缓冲：父域每侧约 1/3 的区域作为缓冲区。

**来源**: [WPS Best Practices](https://waipangsze.github.io/2023/04/30/WPS_namelist_wps_Best_Practices/), ETH Zurich Technical Report

## 规则 5：i_parent_start / j_parent_start 的隐含约束

```
(i_parent_start - 1) % ratio == 0
(j_parent_start - 1) % ratio == 0
```

这不是 WRF 强制报错的规则，但违反时可能导致子域网格与父域网格不对齐，在反馈插值时产生误差。

**来源**: WRF 源代码 `module_initialize_real.F`，嵌套边界插值逻辑
