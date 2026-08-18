# ERA5 下载

本文件用于 WRF 输入气象驱动数据的 ERA5 下载、进度检查和数据就绪确认。

## 背景

ERA5 再分析数据通过 ECMWF CDS API 获取。官方服务器处理请求可能耗时较长，下载应作为 `DownloadRun` 记录，而不是让 Agent 同步等待。

```text
download_wrf_input
  → 生成 CDSAPI 下载脚本
  → 后台子进程运行
  → 返回 download_run_id
  → check_download_progress 查询状态
  → 下载完成后 check_data_source 确认数据就绪
  → 将结果登记为 Artifact
```

## 生命周期记录

下载流程应映射到新生命周期：

- `DownloadRun`：记录一次 ERA5 下载任务。
- `download_run_id`：一次下载任务的生命周期标识。
- `Artifact`：下载完成后的 GRIB、NetCDF 或中间文件集合。
- `WorkflowStep`：通常属于 `data-preparation` 步骤。

工具返回值应以 `download_run_id` 作为后续查询和记录入口。

## 工具

- `download_wrf_input(source_id, params_json, project_id, conversation_id, simulation_case_id, workflow_step_id)`：提交后台下载任务。当前 `source_id` 支持 `era5`。
- `check_download_progress(project_id, conversation_id, simulation_case_id, download_run_id)`：查询下载任务进度；不传 `download_run_id` 时返回当前 `SimulationCase` 下全部下载记录。
- `list_download_runs(project_id, conversation_id, simulation_case_id)`：列出当前 `SimulationCase` 下所有 `DownloadRun`。
- `check_data_source`：下载完成后确认数据是否满足 WRF 输入要求。
- `upload_data`：需要远程运行 WRF 时，将本地数据上传到远程。

调用工具时以实际 tool schema 为准；后续轮询必须使用 `download_run_id`。

## 参数格式

`params_json` 示例：

```json
{"date": "20260522-20260524", "bbox": [15, 85, 45, 125]}
```

- `date`：必填，支持单日 `YYYYMMDD` 或范围 `YYYYMMDD-YYYYMMDD`。
- `bbox`：可选，格式为 `[lat_min, lon_min, lat_max, lon_max]`；不传时使用默认区域。
- `output_dir`：可选，默认写入 `data/sources/wrf_input/`。

## 工作流

1. 从 `SimulationCase` 或当前 `WorkflowStep` 中读取已确认的 `target_time`、`target_timezone`、`simulation_time`、`target_area` 和 `simulation_domain`。
2. 将已确认的模拟时间转换为 UTC ERA5 日期范围。只有用户明确要求或确认后才包含 spin-up；不得为 `proposed` spin-up 下载额外数据。
3. 将计算区域转换为 `bbox`，不要用用户目标小区域替代模式边界所需区域。
4. 调用 `download_wrf_input` 提交下载，并记录返回的 `download_run_id`。
5. 用 `check_download_progress(download_run_id=...)` 轮询或在后续轮次恢复。
6. 下载完成后调用 `check_data_source`，确认 GRIB 文件齐全。
7. 将下载结果登记为 `Artifact`，并与当前 `WorkflowStep` 关联。
8. 需要远程运行时再调用 `upload_data`。
   - 先列出当前模拟时段实际需要的 ERA5 文件名，再调用 `upload_data(data_type="ERA5", file_names=[...])`。
   - `file_names` 只写文件名，不写本地目录，不传任何生命周期 ID。
   - 不得因为本地目录还有其它日期文件就整目录上传。

## 注意事项

- 下载前依次检查当前 Artifact、本地公共目录和远程 ERA5 目录，并核对实际 UTC 时间、层次、变量和空间覆盖。已满足要求时必须复用，不能仅凭文件名猜测不足后重复下载。
- 如果 `data/sources/wrf_input/` 已有目标日期文件，下载工具会跳过已有数据。
- 不要把 `download_wrf_input` 的返回理解为“下载完成”；它通常只是“任务已提交”。
- 不要跳过 `check_data_source`，因为下载完成不等于 WRF 可直接使用。
- CDS API 凭据或网络错误属于数据准备失败，应记录到 `DownloadRun` 和当前 `WorkflowStep`，并给出用户可处理的信息。
- HTTP 400、401、403、连接错误或其它状态码不能直接解释为“数据未发布”。必须读取并报告下载任务保存的实际 API 错误；没有证据时只说明请求失败，不推测原因。
