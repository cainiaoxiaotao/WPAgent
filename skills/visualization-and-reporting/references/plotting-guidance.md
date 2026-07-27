# 绘图指导

本文件用于编写 `execute_python` 绘图代码、选择图表样式和组织图片输出。

## 工具能力

- `generate_plots`：查询可用图种和绘图提示，不直接保证完成最终图。
- `extract_metrics`：从 WRF 输出提取基础统计指标。
- `execute_python`：执行本地 Python 代码，可使用 `numpy`、`xarray`、`pandas`、`matplotlib`、`Path`、`json`、`re`、`os`。
- `publish_artifact`：把生成文件复制到唯一 Artifact 目录，生成内容清单并返回稳定 `content_urls`。
- `read_file`：读取小型文本、JSON 报告或脚本输出。
- `generate_simulation_report`：生成并登记 Markdown 报告 Artifact。

## 输出路径

绘图过程先把工作文件保存在当前案例的工作目录：

```text
code/V4/data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}/work/{agent_run_id}/plots/
```

生成完成后调用 `publish_artifact`，由工具复制到唯一目录：

```text
.../simulation_cases/{simulation_case_id}/artifacts/plot/{artifact_id}/
```

不得让 Python 代码直接创建或覆盖 `artifacts/` 中的最终文件。不同绘图尝试使用不同工作文件名；发布后以 `artifact_id` 和 `content_urls` 为准。

不要写入：

- `C:\WINDOWS\TEMP`
- 系统临时目录
- 全局 `data/plots`
- 远程服务器运行目录
- 与当前 `SimulationCase` 无关的旧目录

## Python 绘图模板要求

使用 `execute_python` 时，代码应包含：

1. 输入路径存在性检查。
2. 输出目录创建。
3. 变量和单位确认。
4. 图表文件保存。
5. 一个 JSON 摘要文件，记录输入文件、输出图片、变量、domain、时间范围和重要统计值。

示例结构：

```python
from pathlib import Path
import json
import xarray as xr
import matplotlib.pyplot as plt

case_dir = Path("data/projects/{project_id}/conversations/{conversation_id}/simulation_cases/{simulation_case_id}")
wrf_dir = case_dir / "runs" / "{software_run_id}" / "wrf_output" / "wrf"
plot_dir = case_dir / "work" / "{agent_run_id}" / "plots"
plot_dir.mkdir(parents=True, exist_ok=True)

files = sorted(wrf_dir.glob("wrfout_d04_*"))
if not files:
    raise FileNotFoundError(f"No d04 wrfout files in {wrf_dir}")

ds = xr.open_dataset(files[-1])
fig_path = plot_dir / "d04_t2_target_time.png"

plt.figure(figsize=(8, 6))
(ds["T2"].isel(Time=0) - 273.15).plot(cmap="turbo")
plt.title("WRF d04 T2 at target time")
plt.savefig(fig_path, dpi=180, bbox_inches="tight")
plt.close()

summary_path = plot_dir / "d04_t2_target_time.summary.json"
summary_path.write_text(json.dumps({
    "input_file": str(files[-1]),
    "output_figure": str(fig_path),
    "variable": "T2",
    "unit": "degC",
    "domain": "d04",
}, ensure_ascii=False, indent=2), encoding="utf-8")

print(json.dumps({"figure": str(fig_path), "summary": str(summary_path)}, ensure_ascii=False))
```

实际代码必须替换模板中的 ID 和路径，不能原样保留占位符。代码成功后调用 `publish_artifact`，将图片和对应 JSON 摘要一起发布；只有发布结果中的 URL 可以用于 Markdown 图片。

## 图表原则

- 默认围绕 `target_area` 和 `target_time` 出图。
- 每张图必须包含变量名、单位、时间、domain、空间范围和数据来源。
- 对比图必须说明参考数据来源、插值或匹配方式。
- 连续变量使用顺序色标，差值图使用发散色标。
- 风场图应避免矢量过密，可以抽稀显示。
- 色彩应清晰可辨，避免依赖单一颜色表达关键结论。

## 图片展示

最终回复使用 `publish_artifact` 返回的 `content_urls[].url`。不要给出裸本地路径，不要拼写 `/api/media/...`，也不要重复使用旧 Artifact URL 冒充新图片。

## 性能注意

- 大型 NetCDF 文件按变量和时间切片读取。
- 先用少量文件验证代码，再批量生成。
- 图表生成失败时保留错误信息和脚本摘要，便于恢复。
