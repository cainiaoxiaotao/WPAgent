# PALM 50×50 网格多核运行需显式指定 mpi_ranks_override：multigrid 均匀分解 + Open MPI slots 双重约束

**记录时间**: 2026-08-09 14:12:20
**标签**: palm, execution, multigrid, mpi_ranks, slots, multi-core, troubleshooting

## 场景
PALM 城市 LES，50×50 网格（nx=ny=49，dx=dy=20m），psolver=multigrid，远程 48 核。用户硬约束 multi_core_run（尽可能多核）。palm-execution 阶段。

## 症状
1. 自动测算 25 进程（5×5）启动失败：Open MPI 报 "There are not enough slots available"（swrun_20260809_111635_397315 failed）。
2. 显式 mpi_ranks_override=20 也失败（swrun_20260809_113101_fa5a4e failed）。
3. mpi_ranks_override=10（2×5 分解）正式运行成功（swrun_20260809_113507_26ecb9 completed，17807 步/782s 完成 3 小时模拟）。

## 原因
- multigrid 求解器要求每个方向的进程分解必须均匀且网格点数可被整除：50×50 网格的可行分解为 50 的因数组合（1, 2, 5, 10, 25, 50），所以 2×5=10 可行、5×5=25 理论上也可行但受 slots 限制。
- Open MPI 可用 slots 受远程 hostfile/残留作业影响，不等于物理核数（48 逻辑核），25 超出可用 slots 失败；10 在 slots 内成功。

## 动作
正式运行前用 ssh 检查残留 mpirun/palm 进程；对 50×50 网格显式传 mpi_ranks_override=10（2×5 均匀分解），不依赖工具自动测算。

## 结果
成功。PALM 正式运行 completed，输出 3 个 NetCDF（3d/pr/ts），180 时间步覆盖 3 小时完整时段，L1-L4 验证通过。

## 边界
- 适用于 PALM 25.10 + multigrid + 50×50 网格场景。
- 进程数选择应先确认远程可用 slots（ps 检查残留作业），再按网格因数选择均匀分解（multigrid 要求）。
- 若换 POISFFT 或更大网格，分解约束不同，需重新测算。

## 置信度
medium：本 case 一次完整成功验证；多 case 泛化尚未复现。