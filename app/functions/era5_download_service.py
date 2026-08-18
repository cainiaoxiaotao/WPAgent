"""ERA5 数据下载服务 — 提交 → 后台子进程 → 轮询。

解决 CDS API 下载阻塞问题：
  官方服务器处理请求可能耗时 10-30 分钟。
  如果 agent 同步等待，会卡住整个工作流。

本模块将下载提交到独立子进程，agent 可随时查询进度。

目录结构:
  data/sources/wrf_input/.download_jobs/{job_id}/
    status.json    — {"status": "running|completed|failed", "progress": {...}}
    script.py      — 生成的 CDSAPI 下载脚本（可独立运行）
    stdout.log     — 子进程标准输出
    stderr.log     — 子进程错误输出
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path
from string import Template

# ── 路径 ──────────────────────────────────────────────────────────────────

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_OUTPUT = _PROJECT_ROOT / "data" / "sources" / "wrf_input"
_JOBS_DIR = _DEFAULT_OUTPUT / ".download_jobs"

ERA5_2D_VARIABLES = [
    "10m_u_component_of_wind",
    "10m_v_component_of_wind",
    "2m_temperature",
    "mean_sea_level_pressure",
    "sea_surface_temperature",
    "skin_temperature",
    "snow_albedo",
    "snow_depth",
    "snowfall",
    "soil_temperature_level_1",
    "soil_type",
    "surface_pressure",
    "total_precipitation",
    "soil_temperature_level_2",
    "soil_temperature_level_3",
    "soil_temperature_level_4",
    "volumetric_soil_water_layer_1",
    "volumetric_soil_water_layer_2",
    "volumetric_soil_water_layer_3",
    "volumetric_soil_water_layer_4",
]
ERA5_3D_VARIABLES = [
    "geopotential",
    "relative_humidity",
    "specific_humidity",
    "temperature",
    "u_component_of_wind",
    "v_component_of_wind",
]
ERA5_PRESSURE_LEVELS = [
    "1", "2", "3", "5", "7", "10", "20", "30", "50",
    "70", "100", "125", "150", "175", "200", "225", "250",
    "300", "350", "400", "450", "500", "550", "600",
    "650", "700", "750", "775", "800", "825", "850", "875",
    "900", "925", "950", "975", "1000",
]
ERA5_HOURS = [f"{hour:02d}:00" for hour in range(24)]
_DOWNLOAD_MANIFEST_VERSION = 1


def _get_jobs_dir() -> Path:
    _JOBS_DIR.mkdir(parents=True, exist_ok=True)
    return _JOBS_DIR


# ── CDSAPI 脚本模板 ───────────────────────────────────────────────────────
# 基于 V0/tmp/download.py 的已验证模式，增加：
#   - 按天拆分（每天一个 2D+3D 请求，某天失败不影响其他天）
#   - 进度文件写入（子进程更新 status.json）
#   - 重试机制（SSL 超时 / 服务器繁忙时自动重试）

_SCRIPT_TEMPLATE = Template(r'''"""ERA5 下载任务 — 由 era5_download_service 自动生成。"""
import cdsapi
import json
import os
import sys
import time
import traceback
from pathlib import Path

# ── 参数 ──────────────────────────────────────────────────────────────
JOB_DIR = Path(r"$job_dir")
OUTPUT_DIR = Path(r"$output_dir")
STATUS_FILE = JOB_DIR / "status.json"
PROGRESS_LOG_FILE = Path($progress_log_path_json) if $progress_log_path_json else None
DAYS = $days_json
AREA_CDS = $area_cds_json
MAX_RETRIES = 3
RETRY_DELAY = 15  # seconds

VARS_2D = $vars_2d_json
VARS_3D = $vars_3d_json
PRESSURE_LEVELS = $pressure_levels_json
HOURS = $hours_json
MANIFEST_VERSION = $manifest_version


def update_status(state, message="", progress=None):
    s = {"status": state, "message": message}
    if progress:
        s["progress"] = progress
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")


def emit_progress(completed, total, phase):
    percent = completed / total * 100 if total else 0.0
    bar_width = 20
    filled = min(bar_width, round(percent / 100 * bar_width))
    bar = "#" * filled + "-" * (bar_width - filled)
    line = (
        f'[DOWNLOAD] source=ERA5 [{bar}] {percent:.1f}% '
        f'files={completed}/{total} phase="{phase}"'
    )
    try:
        print(line, flush=True)
    except OSError:
        # 后台进程可能在启动它的终端退出后失去标准输出，文件进度仍应继续记录。
        pass
    with (JOB_DIR / "stdout.log").open("a", encoding="utf-8") as stream:
        stream.write(line + "\n")
    if PROGRESS_LOG_FILE is not None:
        try:
            PROGRESS_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with PROGRESS_LOG_FILE.open("a", encoding="utf-8") as stream:
                stream.write(
                    f'  {time.strftime("%H:%M:%S")} [INFO] {line}\n'
                )
        except OSError:
            pass


def retrieve_with_retry(client, dataset, req, path):
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            client.retrieve(dataset, req, path)
            return True
        except Exception as e:
            last_err = e
            if attempt < MAX_RETRIES:
                update_status("running", f"Retry {attempt}/{MAX_RETRIES}: {str(e)[:80]}", None)
                time.sleep(RETRY_DELAY)
            continue
    raise last_err


def manifest_path(path):
    return Path(str(path) + ".manifest.json")


def expected_manifest(dataset, variables, date_key, pressure_levels=None):
    return {
        "schema_version": MANIFEST_VERSION,
        "dataset": dataset,
        "variables": variables,
        "pressure_levels": pressure_levels or [],
        "hours": HOURS,
        "date": date_key,
        "area": AREA_CDS,
    }


def is_verified_download(path, expected):
    target = Path(path)
    sidecar = manifest_path(target)
    if not target.is_file() or target.stat().st_size <= 0 or not sidecar.is_file():
        return False
    try:
        actual = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    for key, value in expected.items():
        if actual.get(key) != value:
            return False
    return actual.get("file_size") == target.stat().st_size


def retrieve_atomic(client, dataset, req, path, expected):
    target = Path(path)
    partial = Path(str(target) + ".part")
    partial.unlink(missing_ok=True)
    try:
        retrieve_with_retry(client, dataset, req, str(partial))
        if not partial.is_file() or partial.stat().st_size <= 0:
            raise RuntimeError(f"Downloaded file is empty: {partial}")
        os.replace(partial, target)
        manifest = dict(expected)
        manifest["file_size"] = target.stat().st_size
        manifest_path(target).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    finally:
        partial.unlink(missing_ok=True)


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    total = len(DAYS) * 2
    completed = 0
    update_status("running", f"Download started: {len(DAYS)} days", {"completed": 0, "total": total})
    c = cdsapi.Client()

    for year, month, day in DAYS:
        date_key = f"{year}{month}{day}"

        path_2d = str(OUTPUT_DIR / f"2d_{date_key}_1.grib")
        expected_2d = expected_manifest(
            "reanalysis-era5-single-levels", VARS_2D, date_key
        )
        if not is_verified_download(path_2d, expected_2d):
            update_status("running", f"Downloading 2D {year}-{month}-{day}",
                          {"completed": completed, "total": total, "phase": f"2D {date_key}"})
            request_2d = {
                "product_type": ["reanalysis"],
                "format": "grib",
                "download_format": "unarchived",
                "variable": VARS_2D,
                "year": [year], "month": [month], "day": [day],
                "time": HOURS, "area": AREA_CDS,
            }
            retrieve_atomic(
                c, "reanalysis-era5-single-levels", request_2d, path_2d, expected_2d
            )
        completed += 1
        emit_progress(completed, total, f"2D {date_key}")

        path_3d = str(OUTPUT_DIR / f"3d_{date_key}_1.grib")
        if not Path(path_3d).exists():
            update_status("running", f"Downloading 3D {year}-{month}-{day}",
                          {"completed": completed, "total": total, "phase": f"3D {date_key}"})
            request_3d = {
                "product_type": ["reanalysis"],
                "format": "grib",
                "download_format": "unarchived",
                "variable": VARS_3D,
                "pressure_level": PRESSURE_LEVELS,
                "year": [year], "month": [month], "day": [day],
                "time": HOURS, "area": AREA_CDS,
            }
            expected_3d = expected_manifest(
                "reanalysis-era5-pressure-levels",
                VARS_3D,
                date_key,
                PRESSURE_LEVELS,
            )
            retrieve_atomic(
                c, "reanalysis-era5-pressure-levels", request_3d, path_3d, expected_3d
            )
        completed += 1
        emit_progress(completed, total, f"3D {date_key}")

    update_status("completed", f"All done: {len(DAYS)} days, {total} files",
                  {"completed": total, "total": total})


if __name__ == "__main__":
    try:
        main()
    except Exception:
        tb = traceback.format_exc()
        update_status("failed", tb[:500])
        sys.exit(1)
''')


# ── 公共 API ──────────────────────────────────────────────────────────────


def submit_download(params: dict, *, progress_log_path: str = "") -> dict:
    """提交 ERA5 下载任务。

    Args:
        params: {
            "date": "20260522" 或 "20260522-20260524",   # 必填
            "bbox": [lat_min, lon_min, lat_max, lon_max],  # 可选，默认中国区域
            "output_dir": "/path",                          # 可选
        }
        progress_log_path: 当前 AgentRun 的 readable.log；为空时只输出到终端。

    Returns:
        {"status": str, "job_id": str, "message": str, ...}
    """
    date_str = params.get("date", "")
    bbox = params.get("bbox", None)
    output_dir = params.get("output_dir", "")

    # ── 解析日期 ────────────────────────────────────────────────────
    days = _parse_date_range(date_str)
    if not days:
        return {"status": "failed", "message": f"无法解析日期: {date_str}，格式应为 YYYYMMDD 或 YYYYMMDD-YYYYMMDD"}

    # ── 解析区域 ────────────────────────────────────────────────────
    if bbox and len(bbox) == 4:
        lat_min, lon_min, lat_max, lon_max = bbox
    else:
        # 默认中国区域
        lat_min, lon_min, lat_max, lon_max = 15, 85, 45, 125
    area_cds = [lat_max, lon_min, lat_min, lon_max]  # CDS: N, W, S, E

    # ── 解析输出目录 ────────────────────────────────────────────────
    if not output_dir:
        output_dir = str(_DEFAULT_OUTPUT)
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    # ── 检查现有文件（已下载的不重复请求） ────────────────────────
    existing = _check_existing_files(output_dir, days, area_cds)
    remaining = [d for d in days if tuple(d) not in existing]
    if not remaining:
        return {
            "status": "skipped",
            "message": f"所有 {len(days)} 天的数据已在 {output_dir} 中存在，无需下载",
            "output_dir": output_dir,
            "days_total": len(days),
            "days_existing": len(existing),
        }

    # ── 创建 job ────────────────────────────────────────────────────
    job_id = f"era5_{remaining[0][0]}{remaining[0][1]}{remaining[0][2]}_{uuid.uuid4().hex[:6]}"
    job_dir = _get_jobs_dir() / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    status = {
        "status": "pending",
        "message": "下载任务已创建",
        "progress": {"completed": 0, "total": len(remaining) * 2},
        "params": {
            "date": date_str,
            "bbox": bbox,
            "output_dir": output_dir,
        },
        "days_remaining": len(remaining),
        "days_existing": len(existing),
        "created_at": datetime.now().isoformat(),
    }
    (job_dir / "status.json").write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")

    # ── 生成脚本 ────────────────────────────────────────────────────
    script = _SCRIPT_TEMPLATE.safe_substitute(
        job_dir=str(job_dir),
        output_dir=output_dir,
        progress_log_path_json=json.dumps(progress_log_path),
        days_json=json.dumps(remaining),
        area_cds_json=json.dumps(area_cds),
        vars_2d_json=json.dumps(ERA5_2D_VARIABLES),
        vars_3d_json=json.dumps(ERA5_3D_VARIABLES),
        pressure_levels_json=json.dumps(ERA5_PRESSURE_LEVELS),
        hours_json=json.dumps(ERA5_HOURS),
        manifest_version=str(_DOWNLOAD_MANIFEST_VERSION),
    )
    script_path = job_dir / "script.py"
    script_path.write_text(script, encoding="utf-8")
    # 状态文件和日志也显式用 UTF-8 写入
    (job_dir / "stdout.log").write_text("", encoding="utf-8")
    (job_dir / "stderr.log").write_text("", encoding="utf-8")

    # ── 启动子进程 ──────────────────────────────────────────────────
    try:
        proc = subprocess.Popen(
            [sys.executable, str(script_path)],
            stdout=subprocess.DEVNULL,
            stderr=open(job_dir / "stderr.log", "w", encoding="utf-8"),
            start_new_session=True,
        )
        status["status"] = "running"
        status["message"] = f"子进程已启动 (PID: {proc.pid})"
        status["pid"] = proc.pid
        (job_dir / "status.json").write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        status["status"] = "failed"
        status["message"] = f"启动子进程失败: {e}"
        (job_dir / "status.json").write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")

    return {
        "status": status["status"],
        "job_id": job_id,
        "job_dir": str(job_dir),
        "output_dir": output_dir,
        "message": status["message"],
        "days_total": len(days),
        "days_remaining": len(remaining),
        "days_existing": len(existing),
        "hint": "工具层会把内部 job_id 记录到 DownloadRun；后续用 download_run_id 查询下载进度",
    }


def check_progress(job_id: str) -> dict:
    """查询下载任务进度。

    Args:
        job_id: submit_download 返回的 job_id

    Returns:
        {"status": str, "message": str, "progress": dict, ...}
    """
    status_file = _get_jobs_dir() / job_id / "status.json"
    if not status_file.exists():
        return {
            "status": "not_found",
            "message": f"任务 {job_id} 不存在",
        }

    try:
        data = json.loads(status_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        return {
            "status": "error",
            "message": f"读取状态失败: {e}",
        }

    # 检查已完成但状态未更新（子进程意外退出）
    if data.get("status") == "running":
        job_dir = status_file.parent
        script_path = job_dir / "script.py"
        if script_path.exists():
            # 检查输出目录是否有新文件产生
            output_dir = data.get("params", {}).get("output_dir", "")
            if output_dir:
                out_path = Path(output_dir)
                if out_path.exists():
                    grib_files = list(out_path.glob("*.grib"))
                    if grib_files:
                        data["output_files_count"] = len(grib_files)

    return data


def list_jobs() -> list[dict]:
    """列出所有下载任务（含历史）。"""
    jobs_dir = _get_jobs_dir()
    if not jobs_dir.exists():
        return []

    jobs = []
    for job_dir in sorted(jobs_dir.iterdir(), reverse=True):
        if not job_dir.is_dir():
            continue
        status_file = job_dir / "status.json"
        if status_file.exists():
            try:
                data = json.loads(status_file.read_text(encoding="utf-8"))
            except Exception:
                data = {"status": "unknown"}
        else:
            data = {"status": "unknown"}
        data["job_id"] = job_dir.name
        data["job_dir"] = str(job_dir)
        jobs.append(data)
    return jobs


# ── 辅助函数 ──────────────────────────────────────────────────────────────


def _parse_date_range(date_str: str) -> list[list[str]]:
    """解析日期字符串为 [[year, month, day], ...] 列表。

    支持格式:
      "20260522"           → 单天
      "20260522-20260524"  → 范围
      "20260522,20260524"   → 逗号分隔（暂不支持）
    """
    from datetime import datetime, timedelta

    if not date_str:
        return []

    date_str = date_str.strip()

    # 范围格式
    if "-" in date_str:
        parts = date_str.split("-")
        if len(parts) != 2:
            return []
        try:
            start = datetime.strptime(parts[0].strip(), "%Y%m%d")
            end = datetime.strptime(parts[1].strip(), "%Y%m%d")
        except ValueError:
            return []
        if end < start:
            return []
        days = []
        cur = start
        while cur <= end:
            days.append([cur.strftime("%Y"), cur.strftime("%m"), cur.strftime("%d")])
            cur += timedelta(days=1)
        return days

    # 单天格式
    try:
        dt = datetime.strptime(date_str, "%Y%m%d")
        return [[dt.strftime("%Y"), dt.strftime("%m"), dt.strftime("%d")]]
    except ValueError:
        return []


def _check_existing_files(
    output_dir: str,
    days: list[list[str]],
    area_cds: list[float],
) -> set[tuple[str, str, str]]:
    """只复用具有完整 2D 下载清单且同时存在 3D 文件的日期。"""
    existing: set[tuple[str, str, str]] = set()
    out = Path(output_dir)
    if not out.exists():
        return existing

    for year, month, day in days:
        date_key = f"{year}{month}{day}"
        # 用 glob 匹配任意计数后缀（_1、_3 等）
        f2d = [
            path
            for path in out.glob(f"2d_{date_key}_*.grib")
            if _is_verified_2d_file(path, date_key, area_cds)
        ]
        f3d = list(out.glob(f"3d_{date_key}_*.grib"))
        if f2d and f3d:
            existing.add((year, month, day))
    return existing


def _is_verified_2d_file(
    path: Path,
    date_key: str,
    area_cds: list[float],
) -> bool:
    """根据下载清单确认 2D 文件的请求参数和文件大小均完整。"""
    manifest_path = Path(str(path) + ".manifest.json")
    if not path.is_file() or path.stat().st_size <= 0 or not manifest_path.is_file():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    expected = {
        "schema_version": _DOWNLOAD_MANIFEST_VERSION,
        "dataset": "reanalysis-era5-single-levels",
        "variables": ERA5_2D_VARIABLES,
        "pressure_levels": [],
        "hours": ERA5_HOURS,
        "date": date_key,
        "area": area_cds,
        "file_size": path.stat().st_size,
    }
    return all(manifest.get(key) == value for key, value in expected.items())
