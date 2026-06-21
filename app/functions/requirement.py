"""需求契约 — 将用户自然语言需求翻译成结构化检查项。

在 WRF 运行前创建。每一步验证都对照此契约。
契约不满足 → Hard Fail，不允许进入下一阶段。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class WrfRequirement:
    """用户对 WRF 模拟的产出要求。

    Attributes:
        domains_required: 必须产出的域编号列表，如 [1,2,3,4]
        inner_dx_m: 最内层网格分辨率（米），如 1000
        t2_range_k: 期望的 2m 温度范围 (min_K, max_K)
        description: 用户原始需求的自然语言描述
    """
    domains_required: list[int] = field(default_factory=lambda: [1])
    inner_dx_m: int | None = None
    t2_range_k: tuple[float, float] | None = None
    description: str = ""

    # ── 检查方法 ──────────────────────────────────────────────────────────

    def check(self, domains: dict[str, dict]) -> dict:
        """检查所有必需域是否存在且可读。

        兼容两种输入格式：
        - validate_wrf 格式: {"exists": bool, "level": str}
        - extract_metrics 格式: {"readable": bool, "error": str}

        Returns:
            {"passed": bool, "missing": [str], "unreadable": [str],
             "errors": [str], "requested": [str], "produced": [str]}
        """
        missing: list[str] = []
        unreadable: list[str] = []
        produced: list[str] = list(domains.keys())

        for d in self.domains_required:
            dkey = f"d{d:02d}"
            drep = domains.get(dkey)
            if drep is None:
                missing.append(dkey)
                continue

            # 尝试判断可读性（兼容两种格式）
            readable = None
            if "readable" in drep:
                readable = drep["readable"]
            elif "level" in drep:
                readable = drep["level"] != "red"

            if readable is False:
                unreadable.append(dkey)

            if drep.get("unreadable") and dkey not in unreadable:
                unreadable.append(dkey)

        passed = len(missing) == 0 and len(unreadable) == 0
        errors = (
            [f"{d}: wrfout 文件缺失" for d in missing]
            + [f"{d}: wrfout 不可读" for d in unreadable]
        )

        return {
            "passed": passed,
            "missing": missing,
            "unreadable": unreadable,
            "errors": errors,
            "requested": [f"d{d:02d}" for d in self.domains_required],
            "produced": sorted(produced),
        }

    def check_readable(self, metrics: dict) -> list[str]:
        """检查所有必需域的 wrfout 可读。返回错误列表。"""
        errors = []
        domains = metrics.get("domains", {})
        for d in self.domains_required:
            dkey = f"d{d:02d}"
            drep = domains.get(dkey, {})
            if not drep.get("readable", False):
                err = drep.get("error", "不可读")
                errors.append(f"{dkey}: {err}")
        return errors

    def check_domains(self, metrics: dict) -> list[str]:
        """检查所有必需域的 wrfout 文件存在。返回错误列表。"""
        errors = []
        domains = metrics.get("domains", {})
        for d in self.domains_required:
            dkey = f"d{d:02d}"
            if dkey not in domains:
                errors.append(f"{dkey}: wrfout 文件缺失")
        return errors

    def check_t2(self, metrics: dict) -> list[str]:
        """检查 T2 在期望范围内。返回错误列表。"""
        if self.t2_range_k is None:
            return []
        errors = []
        t2_min, t2_max = self.t2_range_k
        domains = metrics.get("domains", {})
        for d in self.domains_required:
            dkey = f"d{d:02d}"
            drep = domains.get(dkey, {})
            t2 = drep.get("surface", {}).get("T2", {})
            if t2:
                mean = t2.get("mean")
                if mean is not None and (mean < t2_min or mean > t2_max):
                    errors.append(
                        f"{dkey}: T2 均值 {mean:.1f}K 超出期望范围 "
                        f"[{t2_min:.0f}, {t2_max:.0f}]K"
                    )
        return errors

    def check_metrics(self, metrics: dict) -> dict:
        """检查所有需求契约 (AI 大脑调用入口)。

        聚合 check_domains + check_readable + check_t2 的结果。
        """
        domain_errors = self.check_domains(metrics)
        readable_errors = self.check_readable(metrics)
        t2_errors = self.check_t2(metrics)
        all_errors = domain_errors + readable_errors + t2_errors
        passed = len(all_errors) == 0
        return {
            "passed": passed,
            "total_checks": len(all_errors),
            "errors": all_errors,
            "details": {
                "missing_domains": domain_errors,
                "unreadable": readable_errors,
                "t2_range": t2_errors,
            },
        }

    def to_dict(self) -> dict:
        """转 dict 供 AI 大脑读取。"""
        return {
            "domains_required": self.domains_required,
            "inner_dx_m": self.inner_dx_m,
            "t2_range_k": list(self.t2_range_k) if self.t2_range_k else None,
            "description": self.description,
        }


def estimate_t2_range(
    simulation_start: str = "",
    elevation_m: float = 500,
) -> tuple[float, float] | None:
    """根据季节和海拔估计合理 T2 范围。"""
    try:
        month = int(simulation_start[5:7])
    except Exception:
        return None

    if month in (12, 1, 2):
        base = (265.0, 295.0)
    elif month in (3, 4, 5):
        base = (275.0, 305.0)
    elif month in (6, 7, 8):
        base = (290.0, 320.0)
    else:
        base = (275.0, 305.0)

    cooling = (elevation_m / 100.0) * 0.65
    return (base[0] - cooling, base[1] - cooling)


# ── PALM 需求契约 ─────────────────────────────────────────────────────────


@dataclass
class PalmRequirement:
    """用户对 PALM 模拟的产出要求。

    Attributes:
        output_dt_sec: 期望输出时间间隔（秒）
        required_vars: 期望输出的变量列表（如 ["theta", "u", "v", "w", "e"]）
        min_output_files: 最少预期输出文件数
        xy_resolution_m: 水平网格分辨率（米）
        description: 用户原始需求的自然语言描述
    """
    output_dt_sec: int | None = None
    required_vars: list[str] | None = None
    min_output_files: int = 1
    xy_resolution_m: float | None = None
    description: str = ""

    def check(self, palm_out_dir: str) -> dict:
        """检查 PALM 输出目录是否满足需求契约。

        Args:
            palm_out_dir: PALM 输出目录路径（通常是 trial_dir/palm_output/）

        Returns:
            {"passed": bool, "errors": [str], "warnings": [str],
             "details": {输出文件数, 检测到的变量, 时间间隔等信息}}
        """
        from pathlib import Path
        import xarray as xr

        out_dir = Path(palm_out_dir)
        errors: list[str] = []
        warnings: list[str] = []

        nc_files = sorted(out_dir.glob("*.nc"))
        n_files = len(nc_files)
        detected_vars: set[str] = set()
        actual_dt_sec: int | None = None

        if n_files == 0:
            errors.append("PALM 输出目录下无 .nc 文件")
            return {
                "passed": False, "errors": errors, "warnings": warnings,
                "details": {"n_files": 0, "detected_vars": [], "actual_dt_sec": None},
            }

        # ── 读取第一个文件探测变量和时间信息 ──────────────────────
        try:
            ds = xr.open_dataset(str(nc_files[0]), engine="netcdf4")
            detected_vars = set(ds.data_vars.keys())

            # 尝试推导时间间隔
            if "time" in ds.dims and ds.dims["time"] > 1:
                times = ds.coords.get("time")
                if times is not None and len(times) > 1:
                    import numpy as np
                    tdiffs = np.diff(times.values.astype("datetime64[s]").astype("int64"))
                    actual_dt_sec = int(np.median(tdiffs))
            ds.close()
        except Exception as e:
            errors.append(f"无法读取 PALM 输出文件: {e}")

        # ── 输出文件数检查 ───────────────────────────────────────
        if n_files < self.min_output_files:
            errors.append(
                f"输出文件数 {n_files} 低于最少要求 {self.min_output_files}"
            )

        # ── 输出时间分辨率检查 ───────────────────────────────────
        if self.output_dt_sec is not None and actual_dt_sec is not None:
            if actual_dt_sec != self.output_dt_sec:
                errors.append(
                    f"输出时间间隔 {actual_dt_sec}s 与配置值 {self.output_dt_sec}s 不匹配"
                )

        # ── 变量检查 ─────────────────────────────────────────────
        if self.required_vars:
            missing = [v for v in self.required_vars if v not in detected_vars]
            if missing:
                # PALM 可能使用不同命名约定（如 shf_av 而非 SHF）
                # 不直接报错，先警告
                warnings.append(
                    f"未找到要求的变量: {missing}。"
                    f"PALM 输出中实际变量: {sorted(detected_vars)[:20]}"
                )

        passed = len(errors) == 0
        return {
            "passed": passed,
            "errors": errors,
            "warnings": warnings,
            "details": {
                "n_files": n_files,
                "detected_vars": sorted(detected_vars),
                "actual_dt_sec": actual_dt_sec,
                "expected_dt_sec": self.output_dt_sec,
            },
        }

    def to_dict(self) -> dict:
        return {
            "output_dt_sec": self.output_dt_sec,
            "required_vars": self.required_vars,
            "min_output_files": self.min_output_files,
            "xy_resolution_m": self.xy_resolution_m,
            "description": self.description,
        }
