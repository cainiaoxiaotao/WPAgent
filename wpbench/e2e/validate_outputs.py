from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np


NETCDF_SIGNATURES = (b"CDF\x01", b"CDF\x02", b"\x89HDF\r\n\x1a\n")


def is_real_netcdf(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 1024:
        return False
    with path.open("rb") as stream:
        prefix = stream.read(8)
    return any(prefix.startswith(signature) for signature in NETCDF_SIGNATURES)


def inspect_palm_outputs(
    root: str | Path,
    expected: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root_path = Path(root).resolve()
    expected = expected or {}
    required_dimensions = expected.get("required_dimensions", {})
    required_time = int(required_dimensions.get("time", 180))
    required_x = int(required_dimensions.get("x", 50))
    required_y = int(required_dimensions.get("y", 50))
    candidates = sorted(root_path.rglob("*.nc")) if root_path.exists() else []
    real_files = [path for path in candidates if is_real_netcdf(path)]
    output_files = [
        path for path in real_files
        if any(token in path.name for token in ("_3d", "_pr", "_ts"))
    ]
    result: dict[str, Any] = {
        "root": str(root_path),
        "candidate_nc_count": len(candidates),
        "real_netcdf_count": len(real_files),
        "output_files": [
            {"path": str(path), "bytes": path.stat().st_size}
            for path in output_files
        ],
        "checks": {},
        "passed": False,
    }
    names = [path.name for path in output_files]
    result["checks"]["required_kinds"] = all(
        any(kind in name for name in names) for kind in ("_3d", "_pr", "_ts")
    )
    success_markers = (
        "palmrun finished",
        "palm run finished successfully",
        "end of palm run",
    )
    marker_hits: list[dict[str, str]] = []
    log_candidates = [
        path for path in root_path.rglob("*")
        if path.is_file()
        and (
            path.suffix.lower() in {".log", ".out"}
            or "stdout" in path.name.lower()
            or "_rc." in path.name.lower()
        )
        and path.stat().st_size <= 10 * 1024 * 1024
    ] if root_path.exists() else []
    for path in log_candidates:
        content = path.read_text(encoding="utf-8", errors="replace").lower()
        marker = next((item for item in success_markers if item in content), None)
        if marker:
            marker_hits.append({"path": str(path), "marker": marker})
    result["success_markers"] = marker_hits
    result["checks"]["software_success_marker"] = bool(marker_hits)
    three_d = next((path for path in output_files if "_3d" in path.name), None)
    if three_d is None:
        result["checks"]["three_d_structure"] = False
        return result
    try:
        import netCDF4

        with netCDF4.Dataset(three_d, "r") as dataset:
            dimensions = {name: len(value) for name, value in dataset.dimensions.items()}
            variables = sorted(dataset.variables)
            sampled: dict[str, dict[str, float | int | bool | None]] = {}
            for name in ("u", "v", "w", "theta", "e"):
                variable = dataset.variables.get(name)
                if variable is None:
                    continue
                sample = np.ma.asarray(variable[0])
                values = np.asarray(sample.compressed(), dtype=float)
                finite = values[np.isfinite(values)]
                sampled[name] = {
                    "finite_count": int(finite.size),
                    "min": float(finite.min()) if finite.size else None,
                    "max": float(finite.max()) if finite.size else None,
                    "nonconstant": bool(finite.size and finite.min() != finite.max()),
                }
        result["three_d"] = {
            "path": str(three_d),
            "dimensions": dimensions,
            "variables": variables,
            "sampled_first_time": sampled,
        }
        result["checks"]["three_d_structure"] = (
            dimensions.get("time") == required_time
            and dimensions.get("x") == required_x
            and dimensions.get("y") == required_y
            and {"u", "v", "w", "theta", "e"}.issubset(variables)
        )
        result["checks"]["nontrivial_scientific_values"] = all(
            sampled.get(name, {}).get("finite_count", 0) > 0
            and sampled.get(name, {}).get("nonconstant", False)
            for name in ("u", "v", "w", "theta", "e")
        )
    except Exception as exc:
        result["three_d_error"] = f"{exc.__class__.__name__}: {exc}"
        result["checks"]["three_d_structure"] = False
        result["checks"]["nontrivial_scientific_values"] = False
    result["passed"] = all(result["checks"].values())
    return result


def inspect_wrf_outputs(
    root: str | Path,
    expected: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root_path = Path(root).resolve()
    expected = expected or {}
    required_domains = int(expected.get("required_domains", 1))
    candidates = sorted(
        path
        for path in root_path.rglob("wrfout_d0*")
        if path.is_file()
    ) if root_path.exists() else []
    real_files = [path for path in candidates if is_real_netcdf(path)]
    result: dict[str, Any] = {
        "root": str(root_path),
        "candidate_wrfout_count": len(candidates),
        "real_netcdf_count": len(real_files),
        "output_files": [
            {"path": str(path), "bytes": path.stat().st_size}
            for path in real_files
        ],
        "checks": {},
        "passed": False,
    }
    domains = {
        token
        for path in real_files
        for token in ("d01", "d02", "d03", "d04")
        if token in path.name
    }
    result["domains"] = sorted(domains)
    result["checks"]["required_domains"] = len(domains) >= required_domains

    marker_hits: list[dict[str, str]] = []
    if root_path.exists():
        for path in root_path.rglob("rsl.out.0000"):
            if not path.is_file() or path.stat().st_size > 20 * 1024 * 1024:
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
            if "SUCCESS COMPLETE WRF" in content:
                marker_hits.append({
                    "path": str(path),
                    "marker": "SUCCESS COMPLETE WRF",
                })
    result["success_markers"] = marker_hits
    result["checks"]["software_success_marker"] = bool(marker_hits)

    sample_file = real_files[0] if real_files else None
    if sample_file is None:
        result["checks"]["wrf_structure"] = False
        result["checks"]["nontrivial_scientific_values"] = False
        return result
    try:
        import netCDF4

        with netCDF4.Dataset(sample_file, "r") as dataset:
            dimensions = {name: len(value) for name, value in dataset.dimensions.items()}
            variables = sorted(dataset.variables)
            sampled: dict[str, dict[str, float | int | bool | None]] = {}
            for name in ("T2", "U10", "V10"):
                variable = dataset.variables.get(name)
                if variable is None:
                    continue
                sample = np.ma.asarray(variable[0])
                values = np.asarray(sample.compressed(), dtype=float)
                finite = values[np.isfinite(values)]
                sampled[name] = {
                    "finite_count": int(finite.size),
                    "min": float(finite.min()) if finite.size else None,
                    "max": float(finite.max()) if finite.size else None,
                    "nonconstant": bool(finite.size and finite.min() != finite.max()),
                }
        result["wrf_sample"] = {
            "path": str(sample_file),
            "dimensions": dimensions,
            "variables": variables,
            "sampled_first_time": sampled,
        }
        result["checks"]["wrf_structure"] = (
            {"Time", "south_north", "west_east"}.issubset(dimensions)
            and {"Times", "XLAT", "XLONG", "T2", "U10", "V10"}.issubset(variables)
        )
        result["checks"]["nontrivial_scientific_values"] = all(
            sampled.get(name, {}).get("finite_count", 0) > 0
            and sampled.get(name, {}).get("nonconstant", False)
            for name in ("T2", "U10", "V10")
        )
    except Exception as exc:
        result["wrf_error"] = f"{exc.__class__.__name__}: {exc}"
        result["checks"]["wrf_structure"] = False
        result["checks"]["nontrivial_scientific_values"] = False
    result["passed"] = all(result["checks"].values())
    return result


def inspect_outputs(case: dict[str, Any], root: str | Path) -> dict[str, Any]:
    if str(case.get("task_type", "")).startswith("wrf_"):
        return inspect_wrf_outputs(root, case.get("expected"))
    return inspect_palm_outputs(root, case.get("expected"))


def write_result(root: str | Path, output: str | Path) -> dict[str, Any]:
    result = inspect_palm_outputs(root)
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return result
