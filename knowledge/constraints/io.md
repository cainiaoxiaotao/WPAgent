# I/O 格式约束

## io_form 可选值

| 值 | 格式 | 特点 |
|:--:|:----|:-----|
| 1 | netCDF classic | 最兼容，无压缩，文件较小 |
| 2 | netCDF-4/HDF5 | 推荐。支持压缩，支持大文件 (>2GB) |
| 5 | GRIB2 | 仅用于输出 |

## 规则 1：所有 io_form 必须一致

```
io_form_history  = 1, 1, 1, 1   ✅
io_form_history  = 1, 2, 1, 1   ❌ 不可混用
```

同一参数的所有域必须设为相同值。

## 规则 2：io_form=2 时注意文件锁定

WRF 在运行时持有 HDF5 文件的写锁。在 WRF 运行期间读取 wrfout 会失败。

正确读取方式：
```bash
# 先 cp 到临时目录再读
cp wrfout_d01_* /tmp/wrfout_d01_read.nc
# 读 /tmp/wrfout_d01_read.nc
```

**来源**: WRF Namelist Best Practices

## 规则 3：建议配置

```
io_form_history  = 1    # 兼容性优先（HDF5 版本不匹配时出 Unknown file format）
io_form_restart  = 2
io_form_input    = 2
io_form_boundary = 2
```

注意：如果系统 HDF5 版本与 WRF 编译所用版本不一致，`io_form=2` 会报 `Unknown file format`。
此时全部设为 1。
