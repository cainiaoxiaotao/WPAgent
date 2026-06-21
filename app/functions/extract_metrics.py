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
    td = Path(trial_dir)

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
        "trial_dir": str(td),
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
    """Extract all metrics for one domain."""
    files = sorted(trial_dir.glob(f"wrfout_d{d:02d}_*"))
    if not files:
        return {"error": "no wrfout files found", "readable": False}

    result: dict[str, Any] = {"file": files[0].name, "readable": False}

    # Try reading with netCDF4 backends
    ds = _open_dataset(files[0])
    if ds is None:
        result["error"] = "unreadable by all backends"
        return result

    result["readable"] = True
    result["grid"] = {
        "west_east": int(ds.sizes.get("west_east", 0)),
        "south_north": int(ds.sizes.get("south_north", 0)),
        "bottom_top": int(ds.sizes.get("bottom_top", 0)),
    }
    result["time_steps"] = int(ds.sizes.get("Time", 1))

    # Surface variables
    surface = {}
    for var, desc in _SURFACE_VARS.items():
        if var in ds.variables:
            v = ds.variables[var][:].astype(np.float64)
            surface[var] = {
                "mean": round(float(np.nanmean(v)), 2),
                "min": round(float(np.nanmin(v)), 2),
                "max": round(float(np.nanmax(v)), 2),
                "std": round(float(np.nanstd(v)), 2),
                "nan_count": int(np.sum(np.isnan(v))),
                "units": desc.split("(")[-1].rstrip(")"),
            }

    # Derived wind speed
    if "U10" in ds.variables and "V10" in ds.variables:
        u10 = ds["U10"][:].astype(np.float64)
        v10 = ds["V10"][:].astype(np.float64)
        ws = np.sqrt(u10**2 + v10**2)
        surface["WSPD10"] = {
            "mean": round(float(np.nanmean(ws)), 2),
            "max": round(float(np.nanmax(ws)), 2),
            "units": "m/s",
        }

    # Total NaN count across surface vars
    total_nan = sum(v.get("nan_count", 0) for v in surface.values())
    result["surface"] = surface
    result["total_nan_cells"] = total_nan

    # Vertical profile at domain center
    if all(v in ds.variables for v in ["T", "U", "V"]):
        nx = result["grid"]["west_east"]
        ny = result["grid"]["south_north"]
        cx, cy = nx // 2, ny // 2
        last_t = -1  # last time step

        profile = {}
        for var in ["T", "U", "V", "W", "QVAPOR"]:
            if var in ds.variables:
                v = ds.variables[var][last_t, :, cy, cx].astype(np.float64)
                if var == "T":
                    v = v + 300.0  # perturbation → full temperature
                profile[var] = {
                    "levels": len(v),
                    "mean": round(float(np.nanmean(v)), 2),
                    "min": round(float(np.nanmin(v)), 2),
                    "max": round(float(np.nanmax(v)), 2),
                }
        result["profile_center"] = profile

    ds.close()
    return result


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
