# validate_output L2 scope=local 传目录路径时 Permission denied（应传 local_files 文件列表）

**记录时间**: 2026-08-01 14:48:46
**标签**: validate_output, 工具Bug, L2验证, local, 目录, Permission denied

## 症状
调用 `validate_output(level=2, scope="local", local_file="D:\\...\\wrf_output\\wrf\\")` 时，L2 验证的三个子检查（profiles/fluxes/turbulence）全部失败，报 `Permission denied`。

## 原因
L2 在本地 scope 下的文件发现逻辑中，profiles/fluxes/turbulence 三个子检查直接对传入的 `local_file` 路径执行 `open()`。当 `local_file` 是一个目录而非单个文件时，`open(目录)` 在 Windows/Linux 上会抛出 `Permission denied`（或 `IsADirectoryError`）。

L1 的本地 scope 能正常遍历目录找到 wrfout 文件，但 L2 的三个子检查没有做类似的目录→文件列表展开。

## 绕过方法
不使用 `local_file`（目录路径），改用 `local_files` 传入 wrfout 文件路径列表：
```
validate_output(level=2, scope="local", local_files=["path/to/wrfout_d04_...", ...])
```
传 5 个 d04 时次文件即可通过 L2 所有检查。

## 修复建议
在 L2 本地 scope 的文件发现逻辑中，先判断 `local_file` 是否为目录：
- 若为目录，递归搜索 `wrfout_d*` 文件，逐个处理
- 若为文件，直接处理

## 适用范围
- `validate_output` 工具 L2 级别
- `scope="local"` 且传入目录路径时触发
- `scope="remote"` 和 `scope="download"` 未经测试，可能有同样问题