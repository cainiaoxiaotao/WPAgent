"""extract_metrics — Step 1: Extract structured metrics from local wrfout files.

Zero judgment — only reads data, never says "good" or "bad".
Works locally on downloaded wrfout files.
"""

from __future__ import annotations

import json, os, re, struct
from pathlib import Path
from typing import Any

import numpy as np

# ── public API ─────────────────────────────────────────────────────────

def extract_wrf_metrics(trial_dir: str, domains: list[int] | None = None) -> dict:
    """Extract metrics from wrfout files in trial_dir.

    Args:
        trial_dir: path containing wrfout_dXX_*, namelist.input, rsl.error.0000
        domains: list of domain numbers to check (auto-detect if None)

    Returns:
        {"trial_dir": str, "domains": {...}, "wrf_log": {...}, "namelist_summary": {...}}
    """
    from app.common.artifact import _filesystem_path

    td = _filesystem_path(trial_dir)

    # Auto-detect domains
    if domains is None:
        wrfout_files = sorted(td.glob("wrfout_d*"))
        domains = sorted(set(
            int(f.name.split("_d")[1].split("_")[0])
            for f in wrfout_files
        ))

    # Per-domain metrics
    domain_metrics = {}
    for d in domains:
        domain_metrics[f"d{d:02d}"] = _extract_domain(td, d)

    # WRF log
    wrf_log = _extract_log(td)

    # Namelist summary
    namelist = _extract_namelist(td)

    return {
        "trial_dir": str(Path(trial_dir)),
        "domains": domain_metrics,
        "wrf_log": wrf_log,
        "namelist_summary": namelist,
    }


# ── domain extraction ──────────────────────────────────────────────────

_SURFACE_VARS = {
    "T2": "2m temperature (K)",
    "Q2": "2m specific humidity (kg/kg)",
    "U10": "10m U wind (m/s)",
    "V10": "10m V wind (m/s)",
    "PSFC": "surface pressure (Pa)",
}

_PROFILE_VARS = {
    "T": "temperature perturbation (K)",
    "U": "x-wind (m/s)",
    "V": "y-wind (m/s)",
    "W": "z-wind (m/s)",
    "QVAPOR": "water vapor mixing ratio (kg/kg)",
}


def _extract_domain(trial_dir: Path, d: int) -> dict:
    """Extract all available times for one domain without making judgments."""
    files = sorted(trial_dir.glob(f"wrfout_d{d:02d}_*"))
    if not files:
        return {"error": "no wrfout files found", "readable": False}

    result: dict[str, Any] = {
        "file": files[0].name,
        "files": [path.name for path in files],
        "file_count": len(files),
        "readable": False,
    }
    per_time: list[dict[str, Any]] = []
    accumulators: dict[str, dict[str, Any]] = {}
    unreadable_files: list[str] = []
    grid: dict[str, int] = {}
    last_dataset = None

    for path in files:
        ds = _open_dataset(path)
        if ds is None:
            unreadable_files.append(path.name)
            continue
        try:
            if not grid:
                grid = {
                    "west_east": _dimension_size(ds, "west_east"),
                    "south_north": _dimension_size(ds, "south_north"),
                    "bottom_top": _dimension_size(ds, "bottom_top"),
                }
            time_count = max(1, _dimension_size(ds, "Time"))
            timestamps = _dataset_timestamps(ds, path, time_count)
            for time_index in range(time_count):
                surface, arrays = _surface_at_time(ds, time_index)
                per_time.append({
                    "timestamp": timestamps[time_index],
                    "file": path.name,
                    "time_index": time_index,
                    "surface": surface,
                })
                for name, values in arrays.items():
                    _update_accumulator(
                        accumulators,
                        name,
                        values,
                        surface[name].get("units", ""),
                    )
            if last_dataset is not None:
                last_dataset.close()
            last_dataset = ds
            ds = None
        finally:
            if ds is not None:
                ds.close()

    if not per_time:
        result.update({
            "error": "unreadable by all backends",
            "unreadable_files": unreadable_files,
        })
        return result

    surface = {
        name: _finalize_accumulator(values)
        for name, values in accumulators.items()
    }
    result.update({
        "readable": True,
        "all_files_readable": not unreadable_files,
        "unreadable_files": unreadable_files,
        "grid": grid,
        "dimensions": grid,
        "time_steps": len(per_time),
        "time_range": {
            "start": per_time[0]["timestamp"],
            "end": per_time[-1]["timestamp"],
        },
        "per_time": per_time,
        "surface": surface,
        "initial_surface": per_time[0]["surface"],
        "final_surface": per_time[-1]["surface"],
        "total_nan_cells": sum(
            values.get("nan_count", 0)
            for values in surface.values()
        ),
    })

    if last_dataset is not None:
        try:
            result["profile_center"] = _center_profile(last_dataset, grid)
        finally:
            last_dataset.close()
    return result


def _dimension_size(dataset: Any, name: str) -> int:
    """Return one dimension size for xarray or netCDF4 datasets."""
    sizes = getattr(dataset, "sizes", None)
    if sizes is not None:
        return int(sizes.get(name, 0))
    dimensions = getattr(dataset, "dimensions", {})
    dimension = dimensions.get(name)
    return len(dimension) if dimension is not None else 0


def _stats(values: np.ndarray, units: str = "") -> dict[str, Any]:
    """Return stable descriptive statistics for one numeric array."""
    array = np.asarray(values, dtype=np.float64)
    finite = array[np.isfinite(array)]
    if finite.size == 0:
        return {
            "mean": None,
            "min": None,
            "max": None,
            "std": None,
            "nan_count": int(array.size),
            "count": 0,
            "units": units,
        }
    return {
        "mean": round(float(np.mean(finite)), 6),
        "min": round(float(np.min(finite)), 6),
        "max": round(float(np.max(finite)), 6),
        "std": round(float(np.std(finite)), 6),
        "nan_count": int(array.size - finite.size),
        "count": int(finite.size),
        "units": units,
    }


def _surface_at_time(
    dataset: Any,
    time_index: int,
) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    """Extract surface arrays and statistics for one output time."""
    arrays: dict[str, np.ndarray] = {}
    surface: dict[str, Any] = {}
    for name, description in _SURFACE_VARS.items():
        if name not in dataset.variables:
            continue
        values = np.asarray(
            dataset.variables[name][time_index],
            dtype=np.float64,
        )
        units = description.split("(")[-1].rstrip(")")
        arrays[name] = values
        surface[name] = _stats(values, units)

    if "U10" in arrays and "V10" in arrays:
        wind_speed = np.hypot(arrays["U10"], arrays["V10"])
        arrays["WSPD10"] = wind_speed
        surface["WSPD10"] = _stats(wind_speed, "m/s")
    return surface, arrays


def _update_accumulator(
    accumulators: dict[str, dict[str, Any]],
    name: str,
    values: np.ndarray,
    units: str,
) -> None:
    """Merge one array into streaming all-time statistics."""
    array = np.asarray(values, dtype=np.float64)
    finite = array[np.isfinite(array)]
    current = accumulators.setdefault(name, {
        "sum": 0.0,
        "sum_squares": 0.0,
        "count": 0,
        "nan_count": 0,
        "min": None,
        "max": None,
        "units": units,
    })
    current["nan_count"] += int(array.size - finite.size)
    if finite.size == 0:
        return
    current["sum"] += float(np.sum(finite))
    current["sum_squares"] += float(np.sum(finite * finite))
    current["count"] += int(finite.size)
    finite_min = float(np.min(finite))
    finite_max = float(np.max(finite))
    current["min"] = (
        finite_min
        if current["min"] is None
        else min(current["min"], finite_min)
    )
    current["max"] = (
        finite_max
        if current["max"] is None
        else max(current["max"], finite_max)
    )


def _finalize_accumulator(values: dict[str, Any]) -> dict[str, Any]:
    """Convert streaming moments into the public metric structure."""
    count = int(values["count"])
    if count == 0:
        return {
            "mean": None,
            "min": None,
            "max": None,
            "std": None,
            "nan_count": int(values["nan_count"]),
            "count": 0,
            "units": values["units"],
        }
    mean = values["sum"] / count
    variance = max(0.0, values["sum_squares"] / count - mean * mean)
    return {
        "mean": round(float(mean), 6),
        "min": round(float(values["min"]), 6),
        "max": round(float(values["max"]), 6),
        "std": round(float(np.sqrt(variance)), 6),
        "nan_count": int(values["nan_count"]),
        "count": count,
        "units": values["units"],
    }


def _dataset_timestamps(
    dataset: Any,
    path: Path,
    time_count: int,
) -> list[str]:
    """Read WRF timestamps, with a filename fallback for one-time files."""
    if "Times" in dataset.variables:
        raw = np.asarray(dataset.variables["Times"][:])
        timestamps: list[str] = []
        for row in raw:
            flat = np.asarray(row).reshape(-1)
            if flat.dtype.kind == "S":
                value = b"".join(flat.tolist()).decode("ascii", errors="replace")
            else:
                value = "".join(str(item) for item in flat.tolist())
            timestamps.append(value.strip().replace("\x00", ""))
        if len(timestamps) == time_count:
            return timestamps

    match = re.search(
        r"(\d{4}-\d{2}-\d{2})_(\d{2})[:_](\d{2})[:_](\d{2})$",
        path.name,
    )
    if match and time_count == 1:
        date, hour, minute, second = match.groups()
        return [f"{date}_{hour}:{minute}:{second}"]
    return [f"{path.name}#{index}" for index in range(time_count)]


def _center_profile(dataset: Any, grid: dict[str, int]) -> dict[str, Any]:
    """Extract the final-time vertical profile at the domain center."""
    if not all(name in dataset.variables for name in ["T", "U", "V"]):
        return {}
    cx = grid.get("west_east", 0) // 2
    cy = grid.get("south_north", 0) // 2
    profile: dict[str, Any] = {}
    for name in ["T", "U", "V", "W", "QVAPOR"]:
        if name not in dataset.variables:
            continue
        values = np.asarray(
            dataset.variables[name][-1, :, cy, cx],
            dtype=np.float64,
        )
        if name == "T":
            values = values + 300.0
        stats = _stats(values)
        stats["levels"] = len(values)
        profile[name] = stats
    return profile


# ── log extraction ─────────────────────────────────────────────────────

def _extract_log(trial_dir: Path) -> dict:
    """Extract key info from WRF log files."""
    rsl_path = trial_dir / "rsl.error.0000"
    result: dict[str, Any] = {"success": False}

    if not rsl_path.exists():
        result["error"] = "rsl.error.0000 not found"
        return result

    text = rsl_path.read_text(encoding="utf-8", errors="replace")

    result["success"] = "SUCCESS COMPLETE" in text
    result["cfl_count"] = len(re.findall(r"(?i)CFL", text))
    result["fatal_count"] = len(re.findall(r"(?i)FATAL CALLED", text))

    # Extract simulation times
    times = re.findall(r"Timing for main: time (\S+) on domain", text)
    if times:
        result["sim_time_first"] = times[0]
        result["sim_time_last"] = times[-1]

    return result


# ── namelist summary ────────────────────────────────────────────────────

def _extract_namelist(trial_dir: Path) -> dict:
    """Extract key parameters from namelist.input."""
    nl_path = trial_dir / "namelist.input"
    if not nl_path.exists():
        return {"error": "namelist.input not found"}

    text = nl_path.read_text(encoding="utf-8", errors="replace")

    # Extract key params with regex
    extract = {}
    patterns = {
        "max_dom": r"max_dom\s*=\s*(\d+)",
        "e_we": r"e_we\s*=\s*([\d,\s]+)",
        "dx": r"^\s*dx\s*=\s*([\d,\s]+)",
        "dy": r"^\s*dy\s*=\s*([\d,\s]+)",
        "time_step": r"time_step\s*=\s*(\d+)",
        "mp_physics": r"mp_physics\s*=\s*([\d,\s]+)",
        "bl_pbl_physics": r"bl_pbl_physics\s*=\s*([\d,\s]+)",
        "sf_sfclay_physics": r"sf_sfclay_physics\s*=\s*([\d,\s]+)",
        "sf_surface_physics": r"sf_surface_physics\s*=\s*([\d,\s]+)",
    }
    for key, pat in patterns.items():
        m = re.search(pat, text, re.MULTILINE)
        if m:
            val = m.group(1).strip()
            extract[key] = val

    return extract


# ── dataset opener with fallback ────────────────────────────────────────

def _open_dataset(path: Path):
    """Open wrfout with multi-backend fallback."""
    engines = ["netcdf4", "h5netcdf"]
    for engine in engines:
        try:
            import xarray as xr
            return xr.open_dataset(str(path), engine=engine)
        except Exception:
            continue
    # Last resort: direct netCDF4
    try:
        from netCDF4 import Dataset
        return Dataset(str(path), "r")
    except Exception:
        return None
