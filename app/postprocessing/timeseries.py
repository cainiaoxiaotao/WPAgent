"""WRF time series plots — surface variables over simulation time.

Usage:
    from app.postprocessing.timeseries import plot_t2_timeseries, plot_wind_timeseries
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np


def _get_dataset(path: str):
    engines = ["netcdf4", "h5netcdf"]
    for engine in engines:
        try:
            import xarray as xr
            return xr.open_dataset(path, engine=engine)
        except Exception:
            continue
    try:
        from netCDF4 import Dataset
        return Dataset(path, "r")
    except Exception:
        return None


def extract_time_series(wrfout_path: str) -> dict | None:
    """Extract domain-averaged time series of surface variables.

    Returns:
        {"times": ["2025-01-08_00:00:00", ...],
         "T2": {"mean": [271.1, 271.5, ...], "min": [...], "max": [...]},
         "U10": {...}, "V10": {...}, "PSFC": {...},
         "nt": 4, "grid": "24x24"}
    """
    ds = _get_dataset(wrfout_path)
    if ds is None:
        return None

    try:
        # Times
        if "Times" in ds.variables:
            try:
                times_raw = ds["Times"][:]
                if hasattr(times_raw, "values"):
                    times_raw = times_raw.values
                times = []
                for t in times_raw:
                    if isinstance(t, bytes):
                        times.append(t.decode("utf-8").strip())
                    elif isinstance(t, np.ndarray):
                        times.append(b"".join(t).decode("utf-8").strip())
                    else:
                        times.append(str(t).strip())
            except Exception:
                times = [f"t={i}" for i in range(ds.sizes.get("Time", 1))]
        else:
            nt = ds.sizes.get("Time", 1)
            times = [f"t={i}" for i in range(nt)]

        nt = len(times)
        nx = ds.sizes.get("west_east", 0)
        ny = ds.sizes.get("south_north", 0)

        result: dict[str, Any] = {
            "times": times,
            "nt": nt,
            "grid": f"{nx}x{ny}",
        }

        # Domain-average for each surface variable
        for var in ["T2", "Q2", "U10", "V10", "PSFC"]:
            if var in ds.variables:
                v = ds[var][:].astype(np.float64)  # (Time, south_north, west_east)
                # Spatial mean/min/max per time step
                result[var] = {
                    "mean": np.nanmean(v, axis=(1, 2)).tolist(),
                    "min": np.nanmin(v, axis=(1, 2)).tolist(),
                    "max": np.nanmax(v, axis=(1, 2)).tolist(),
                }

        # Derived wind speed
        if "U10" in ds.variables and "V10" in ds.variables:
            u = ds["U10"][:].astype(np.float64)
            v = ds["V10"][:].astype(np.float64)
            ws = np.sqrt(u**2 + v**2)
            result["WSPD10"] = {
                "mean": np.nanmean(ws, axis=(1, 2)).tolist(),
                "max": np.nanmax(ws, axis=(1, 2)).tolist(),
            }

        _close(ds)
        return result

    except Exception as e:
        _close(ds)
        return {"error": str(e)}


def plot_t2_timeseries(
    wrfout_paths: list[str],
    output_path: str,
    labels: list[str] | None = None,
    title: str = "2m Temperature",
) -> bool:
    """Plot T2 time series for one or more wrfout files (for comparison).

    Args:
        wrfout_paths: list of wrfout file paths
        output_path: where to save the PNG
        labels: labels for each wrfout (e.g. domain names or trial numbers)
        title: plot title
    """
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    if labels is None:
        labels = [f"domain {i+1}" for i in range(len(wrfout_paths))]

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    colors = plt.cm.tab10(np.linspace(0, 1, len(wrfout_paths)))

    for i, (path, label, color) in enumerate(zip(wrfout_paths, labels, colors)):
        data = extract_time_series(path)
        if data is None or "T2" not in data:
            continue

        times = range(len(data["times"]))
        t2 = data["T2"]

        # Left: mean T2
        axes[0].plot(times, t2["mean"], "-o", color=color, label=label, linewidth=2)
        axes[0].fill_between(times, t2["min"], t2["max"], color=color, alpha=0.1)

        # Right: T2 range (max-min)
        t2_range = [mx - mn for mx, mn in zip(t2["max"], t2["min"])]
        axes[1].plot(times, t2_range, "-o", color=color, label=label, linewidth=2)

    axes[0].set_xlabel("Time step")
    axes[0].set_ylabel("T2 (K)")
    axes[0].set_title(f"{title} — Mean (shaded: min-max)")
    axes[0].legend()
    axes[0].grid(True, alpha=0.3)

    axes[1].set_xlabel("Time step")
    axes[1].set_ylabel("T2 Range (K)")
    axes[1].set_title(f"{title} — Spatial Variability (max-min)")
    axes[1].legend()
    axes[1].grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    return True


def plot_wind_timeseries(
    wrfout_paths: list[str],
    output_path: str,
    labels: list[str] | None = None,
    title: str = "10m Wind",
) -> bool:
    """Plot wind speed time series."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    if labels is None:
        labels = [f"domain {i+1}" for i in range(len(wrfout_paths))]

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    colors = plt.cm.tab10(np.linspace(0, 1, len(wrfout_paths)))

    for i, (path, label, color) in enumerate(zip(wrfout_paths, labels, colors)):
        data = extract_time_series(path)
        if data is None or "WSPD10" not in data:
            continue

        times = range(len(data["times"]))
        ws = data["WSPD10"]

        axes[0].plot(times, ws["mean"], "-o", color=color, label=label, linewidth=2)
        axes[0].fill_between(times, [0]*len(ws["mean"]), ws["max"],
                            color=color, alpha=0.1)

        # U/V components
        if "U10" in data and "V10" in data:
            axes[1].plot(data["U10"]["mean"], data["V10"]["mean"], "-o",
                        color=color, label=label, linewidth=2)

    axes[0].set_xlabel("Time step")
    axes[0].set_ylabel("Wind Speed (m/s)")
    axes[0].set_title(f"{title} — Mean (shaded: 0-max)")
    axes[0].legend()
    axes[0].grid(True, alpha=0.3)

    axes[1].set_xlabel("U10 (m/s)")
    axes[1].set_ylabel("V10 (m/s)")
    axes[1].set_title(f"{title} — Hodograph")
    axes[1].legend()
    axes[1].grid(True, alpha=0.3)
    if data and "U10" in data:
        axes[1].axhline(y=0, color="gray", linewidth=0.5)
        axes[1].axvline(x=0, color="gray", linewidth=0.5)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    return True


def _close(ds):
    try:
        ds.close()
    except Exception:
        pass
