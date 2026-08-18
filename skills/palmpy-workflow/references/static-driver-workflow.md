# PALMPY static driver 流程

本文件用于 PALMPY 静态驱动场生成，包括 GIS 数据准备、配置生成和运行。

## 前置条件

- `SimulationCase` 中已明确 PALM 目标区域、网格分辨率和模拟范围。
- data-preparation 已准备或确认地形、土地利用、建筑物等 GIS 数据。
- 远程 PALMPY 环境已通过 `check_palm_env(scope="palmpy")` 或等价检查。
- 已读取 [PALM driver 与网格契约](../../palm-driver-generation/references/palm-driver-contract.md)，并明确 PALM namelist 的 `nx/ny` 是最大索引，static driver 的 `x/y` 维度应为 `nx+1/ny+1`。

## 工具

- `query_knowledge("palm/palmpy_config")`：查询 PALMPY 参数说明、默认值和典型配置。
- `clip_raster(target_crs="auto_utm")`：在本地裁剪并真正重投影 DEM、土地利用栅格；如果需要 PALM 精确网格，可使用 `target_bounds`、`target_width`、`target_height` 强制输出尺寸。
- `reproject_vector(target_crs="auto_utm")`：在本地重投影建筑物等矢量数据。
- `generate_palmpy_config`：生成 palmpy.ini。
- `validate_palm_config`：校验配置及空间契约，通过后自动激活该 ConfigVersion。
- `fetch_data` / `list_sources` / `inspect_source`：准备 DEM、土地利用和建筑物数据。
- `upload_palm_data(config_version_id=...)`：只上传已激活配置绑定的 GIS 数据。
- `run_palmpy`：远程执行 PALMPY。

## 流程

1. 查询 PALMPY 参数知识，不凭训练数据猜参数。
2. 确认 terrain、landuse、building 数据是否已存在；缺数据时回到 `data-preparation`。
3. 所有空间处理必须在本地完成。对 DEM 使用 `clip_raster(target_crs="auto_utm", resampling="bilinear")`，对土地利用分类栅格使用 `resampling="nearest"`，对建筑物使用 shapefile 文件组；若需要重投影，使用 `reproject_vector(target_crs="auto_utm", output_format="shapefile")`。DEM、土地利用和建筑必须使用同一目标 PALM 域契约；不要让 PALMPY 在远程运行时再临时决定投影或范围。
4. 检查每个工具返回的 `target_crs`。全部输入必须相同，而且必须是当地米制投影；成都通常得到 `EPSG:32648`，北京通常得到 `EPSG:32650`，但不得写死地区编号。
5. 使用 `generate_palmpy_config` 生成配置。`params_json` 只能使用工具 Schema 中的规范字段，不能把 `palmpy.ini` 的 `casename`、`mapdialect`、`dhm`、`bb`、`xlen`、`xmin` 等原始字段直接传入。必须提供中心经纬度、PALM 网格参数及启用要素对应的处理后本地文件路径；建筑路径必须指向 `.shp` 主文件，不要传 `.geojson`；不要手工计算 UTM、`input_crs_epsg`、`xlen/ylen` 或 `xmin/ymin`。该工具会按当前 PALM 域契约自动把 DEM 和 landuse 对齐到 `nx+1` × `ny+1` 的精确栅格，后续应使用工具返回和 ConfigVersion 记录中的 `aligned_inputs`，不要继续用旧的裁剪结果反复微调 bbox。
6. 使用 `validate_palm_config(config_version_id=...)`。工具会校验配置结构、CRS、覆盖范围、分辨率和域尺寸；通过后自动将该 ConfigVersion 激活，失败则标记为 rejected。若校验指出 `xlen/ylen` 与 `(nx+1)*dx/(ny+1)*dy` 不一致，或输入栅格尺寸、投影、覆盖不一致，必须创建新的子 ConfigVersion 修复，不得直接运行 PALMPY。
7. 只有上一步成功后，才可使用 `upload_palm_data(config_version_id=同一版本)`。上传工具从 ConfigVersion 读取文件清单和独立远程目录，逐项核对文件名与大小；保存返回的 `palm_data_upload` Artifact ID。
8. 使用 `run_palmpy(input_artifact_ids=[上传 Artifact ID])` 执行。不要省略该绑定，也不要传其它 ConfigVersion 的上传产物。
9. 读取本次 `palmpy.log`，记录 PALMPY 输出的 `origin_z` 或 `Topo shifted down by (origin_z)` 数值。只要 static driver 使用真实地形，该值就是后续 WRF4PALM 的 `palm_z_origin`，不得在 dynamic driver 阶段重新估计或默认为 0。
10. 只有独立 SoftwareRun 目录中的预期 static driver 存在、非空且 NetCDF 可读，并通过 static driver 质量检查时，才可接受运行成功。安装目录中的旧文件不能作为成功证据。

11. 如果 PALMPY 报 `operands could not be broadcast together`、`shape mismatch`、`100×100 vs 101×101` 等错误，优先判定为 static 输入网格契约或 PALMPY 栅格化边界问题。处理顺序为：读取 `palmpy.log` → 检查 `palmpy.ini` 的 `xlen/ylen/xres/yres` → 检查 DEM/landuse/building 输入投影和覆盖 → 创建新 ConfigVersion 或重新准备输入。只有这些都正确且仍复现，才在用户确认后把 PALMPY 源码补丁作为临时实验修复。

## Static Driver 质量检查

- DEM、landuse、building 必须使用不同的输入文件或明确不同的数据角色，不得让 DEM 和 landuse 写入同一临时文件名导致相互覆盖。
- 建筑物数据启用时，PALMPY 输入必须是 shapefile 文件组，传给 `generate_palmpy_config` 的路径必须是 `.shp` 主文件，并确保同目录存在 `.dbf`、`.shx`、`.prj`。不要把 `.shp` 改名为 `.geojson`，也不要把 GeoJSON 作为 `gebaeudefoots`。输入矢量必须包含可映射的建筑高度和类型字段。优先使用用户提供且已验证的建筑数据；例如成都已有建筑数据位于 [data/gis/chengdu_building_32648](../../../data/gis/chengdu_building_32648)，其中 `HEIGHT_TOP` 可作为建筑顶高，`HEIGHT_BOT` 可作为底高，`ID` 可作为对象编号，`BLDGTYP` 可作为类型字段。
- landuse 数据必须与 PALMPY `mapdialect` 匹配。若使用 `DM01AVZH24`，应提供该 dialect 可识别的地类字段或对象属性；不要把未映射的 ESRI 分类栅格直接当作可用地表类型。
- static driver 验收时至少检查：`zt` 不是全 0 或全缺测，`surface_fraction` 不是全 0，vegetation/pavement/water 三类地表在同一格点不能互相重叠，启用建筑时必须存在建筑高度或建筑类型相关变量。
- 当前远程 PALMPY 版本在启用 `dopavedbb=True` 时可能触发 `NameError: paved`。若没有经过验证的 pavement 面数据，优先先保持 `enable_pavement=false` 生成 static driver；若生成结果仍含 `pavement_type=0` 且缺少 `pavement_pars`，这属于 static driver 生成或地表映射问题，不得通过修改 `palm_p3d` 伪装修复。
- 若 static driver 中存在 `pavement_type=0`，必须同时具备 PALM 可读取的 `pavement_pars`。否则 PALM 会在运行阶段报 `DRV0018`。
- 若 PALMPY 进程退出码为 0，`zt` 和建筑变量正常，但验收只因 `surface_fraction is all zero or empty` 失败，说明当前土地利用 mapdialect 未能映射本地地类。此时不需要继续重复重跑 PALMPY，也不要询问用户选择方案；`run_palmpy` 会执行受限自动后处理，补齐 `surface_fraction`、`vegetation_type` 和建筑格点 `pavement_type` 后重新验收。验收通过后才能登记 static driver Artifact。
- static driver 的网格、投影、`nx/ny/dx/dy` 和 `origin_z` 共同构成 PALM 静态域契约，后续 dynamic driver 和 PALM namelist 必须沿用，不得各自重新设定。
- static driver 的 `x/y` 维度必须等于 PALM namelist 预期的 `nx+1/ny+1`。如果建筑栅格化后比 DEM 或土地利用少一格，不得进入 WRF4PALM 或 PALM namelist 阶段。

## 注意事项

- PALMPY 与 WRF 独立，不需要 WRF 输出。
- `palmpy_input_dir` 通常由配置读取，不要无根据手动编造。
- 如果用户自带 GIS 数据，优先使用用户数据并记录来源。
- static driver 输出必须覆盖 PALM 计算区域，而不是只覆盖用户分析目标小区域。
- PALM 的 `nx/ny` 是最大网格索引，不是网格点总数；static driver 的 `x/y` 维度必须分别等于 `nx+1/ny+1`，物理宽高分别为 `(nx+1)×dx`、`(ny+1)×dy`。
- `EPSG:4326` 是经纬度坐标，不可直接作为 PALM 米制规则网格的工作 CRS。
- `clip_raster` 返回成功不等于空间一致性通过；必须以 `validate_palm_config` 的空间校验结果为准。
- PALMPY 失败后先读取实际日志和空间校验报告，不得仅凭文件名或元数据宣称重投影成功。
- 配置生成或校验失败时，应根据工具返回的 `errors` 和 `accepted_fields` 创建新的子 ConfigVersion，并填写 `parent_config_version_id`；不得用 `ssh_execute`、重定向或临时 Python 脚本直接创建或改写 `palmpy.ini`。
- 未通过校验时不得先上传数据，也不得运行 PALMPY。
- `run_palmpy` 失败时加载 `recovery-management`，依据该 SoftwareRun 的 `palmpy.log` 和输出验收结果处理；修复后创建新的 ConfigVersion 或新的 SoftwareRun，不覆盖旧记录。
