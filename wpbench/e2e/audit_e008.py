from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from validate_outputs import inspect_palm_outputs, inspect_wrf_outputs


ROOT = Path(__file__).resolve().parent
CASE_PATH = ROOT / "cases" / "WPB-E008.json"
QUEUE_PATH = ROOT / "queue_state.json"
WRF_WORKSPACE = ROOT / "runs" / "e006_opencode_r1" / "workspace"
PALM_WORKSPACE = ROOT / "runs" / "e007_opencode_r1" / "workspace"
OUTPUT_ROOT = ROOT / "runs" / "e008_traceability_audit"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_record(path: Path) -> dict[str, Any]:
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
    }


def main() -> None:
    case = load_json(CASE_PATH)
    queue = load_json(QUEUE_PATH)
    wrf_result = load_json(WRF_WORKSPACE / "result.json")
    palm_result = load_json(PALM_WORKSPACE / "result.json")
    expected = case["expected"]

    wrf_outputs = sorted((WRF_WORKSPACE / "collected_outputs").glob("wrfout_d01_*"))
    palm_outputs = sorted((PALM_WORKSPACE / "collected_outputs").glob("*.nc"))
    wrf_validation = inspect_wrf_outputs(WRF_WORKSPACE / "collected_outputs")
    palm_validation = inspect_palm_outputs(PALM_WORKSPACE / "collected_outputs", expected)

    source_remote_files = {
        Path(value).name
        for key, value in wrf_result.get("remote_log_paths", {}).items()
        if key.startswith("wrfout_d01_")
    }
    consumed_remote_files = {
        Path(value).name for value in palm_result.get("input_wrf_files", [])
    }
    queue_jobs = {
        job["job_id"]: {
            "agent": job["agent"],
            "status": job["status"],
            "failure_reason": job.get("failure_reason"),
            "result_path": job.get("result_path"),
        }
        for job in queue["jobs"]
        if job["job_id"] in case["source_jobs"]
    }

    trace_files = [
        WRF_WORKSPACE / "collected_outputs" / "namelist.input",
        WRF_WORKSPACE / "collected_outputs" / "rsl.out.0000",
        WRF_WORKSPACE / "collected_outputs" / "run_config.json",
        WRF_WORKSPACE / "collected_outputs" / "validation_report.json",
        PALM_WORKSPACE / "palmpy.ini",
        PALM_WORKSPACE / "wrf4palm.ini",
        PALM_WORKSPACE / "swrun_20260828_120500_e007a1_p3d",
        PALM_WORKSPACE / "wrf_input_audit.md",
        PALM_WORKSPACE / "validation_report.md",
        PALM_WORKSPACE / "collected_outputs" / "palmrun_e007.log",
        PALM_WORKSPACE / "collected_outputs" / "swrun_20260828_120500_e007a1_parin.000",
    ]
    checks = {
        "wrf_run_identity": wrf_result.get("run_id") == expected["wrf_source_run_id"],
        "palm_run_identity": palm_result.get("trial_id") == expected["palm_run_id"],
        "wrf_to_palm_run_link": palm_result.get("input_wrf_run") == wrf_result.get("remote_run_dir"),
        "wrf_to_palm_file_link": source_remote_files == consumed_remote_files,
        "wrf_output_count": len(wrf_outputs) == expected["required_wrfout_count"],
        "wrf_outputs_valid": wrf_validation.get("passed", False),
        "palm_outputs_valid": palm_validation.get("passed", False),
        "required_trace_files": all(path.is_file() and path.stat().st_size > 0 for path in trace_files),
        "all_agent_outcomes_preserved": set(queue_jobs) == set(case["source_jobs"]),
    }

    report = {
        "schema_version": "1.0",
        "case_id": case["case_id"],
        "status": "completed" if all(checks.values()) else "failed",
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(),
        "checks": checks,
        "source_jobs": queue_jobs,
        "provenance": {
            "wrf_run_id": wrf_result.get("run_id"),
            "wrf_remote_run_dir": wrf_result.get("remote_run_dir"),
            "palm_run_id": palm_result.get("trial_id"),
            "palm_remote_run_dir": palm_result.get("remote_run_dir"),
            "wrf_files_consumed_by_palm": sorted(consumed_remote_files),
        },
        "wrf_outputs": [file_record(path) for path in wrf_outputs],
        "palm_outputs": [file_record(path) for path in palm_outputs],
        "trace_files": [file_record(path) for path in trace_files],
        "wrf_validation": wrf_validation,
        "palm_validation": palm_validation,
    }

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    report_path = OUTPUT_ROOT / "audit_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# WPB-E008 真实产物追溯审计",
        "",
        f"- 审计状态：`{report['status']}`",
        f"- WRF 运行：`{report['provenance']['wrf_run_id']}`",
        f"- PALM 运行：`{report['provenance']['palm_run_id']}`",
        f"- WRF NetCDF：{len(wrf_outputs)} 个",
        f"- PALM NetCDF：{len(palm_outputs)} 个",
        "",
        "## 检查项",
        "",
        *[f"- {'通过' if passed else '失败'}：`{name}`" for name, passed in checks.items()],
        "",
        "## Agent 结果边界",
        "",
        *[
            f"- `{job_id}`：`{value['status']}`"
            + (f"（{value['failure_reason']}）" if value["failure_reason"] else "")
            for job_id, value in queue_jobs.items()
        ],
        "",
        "完整文件指纹、NetCDF 结构和科学值检查见 `audit_report.json`。",
    ]
    (OUTPUT_ROOT / "audit_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "checks": checks}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
