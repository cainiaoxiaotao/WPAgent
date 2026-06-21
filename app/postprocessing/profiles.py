"""WRF vertical profile plots.

Usage:
    from app.postprocessing.profiles import plot_wind_profile, plot_temperature_profile
    plot_wind_profile("wrfout_d01_2025-01-08_00:00:00", "profile_wind.png")
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

_SURFACE_AXIS = 0  # matplotlib may not be available; use safe imports


def _get_dataset(path: str):
    """Open wrfout with multi-backend fallback."""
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


def extract_profile_data(wrfout_path: str, time_index: int = -1) -> dict | None:
    """Extract vertical profile data at domain center.

    Args:
        wrfout_path: path to wrfout file
        time_index: which time step (-1 = last)

    Returns:
        {"T": [...], "U": [...], "V": [...], "W": [...],
         "QVAPOR": [...], "PH": [...], "levels": int,
         "T_mean": float, "U_mean": float, "grid": str}
    """
    ds = _get_dataset(wrfout_path)
    if ds is None:
        return None

    try:
        nx = int(ds["west_east"].size) if hasattr(ds, 'variables') else int(ds.sizes["west_east"])
        ny = int(ds["south_north"].size) if hasattr(ds, 'variables') else int(ds.sizes["south_north"])
    except Exception:
        nx = int(ds.sizes.get("west_east", 10))
        ny = int(ds.sizes.get("south_north", 10))

    cx, cy = nx // 2, ny // 2
    result: dict[str, Any] = {"grid": f"{nx}x{ny}", "levels": 0}

    # Temperature (perturbation → full)
    if _has_var(ds, "T"):
        t = _read_1d_profile(ds, "T", time_index, cx, cy)
        t = np.array(t) + 300.0
        result["T"] = t.tolist()
        result["T_mean"] = round(float(np.mean(t)), 1)
        result["levels"] = len(t)

    # U, V, W wind components
    for var in ["U", "V", "W"]:
        if _has_var(ds, var):
            result[var] = _read_1d_profile(ds, var, time_index, cx, cy).tolist()
            result[f"{var}_mean"] = round(float(np.mean(result[var])), 2)

    # Water vapor
    if _has_var(ds, "QVAPOR"):
        qv = _read_1d_profile(ds, "QVAPOR", time_index, cx, cy) * 1000.0  # kg/kg → g/kg
        result["QVAPOR"] = qv.tolist()

    # Geopotential height for y-axis (destagger: full levels → half levels)
    if _has_var(ds, "PH") and _has_var(ds, "PHB"):
        ph = np.array(_read_1d_profile(ds, "PH", time_index, cx, cy))
        phb = np.array(_read_1d_profile(ds, "PHB", time_index, cx, cy))
        full_hgt = (ph + phb) / 9.81 / 1000.0  # m → km
        # Destagger: average adjacent full levels to get half-level heights
        hgt = ((full_hgt[:-1] + full_hgt[1:]) / 2.0).tolist()
        result["height_km"] = hgt

    _close(ds)
    return result


def plot_wind_profile(wrfout_path: str, output_path: str,
                      time_index: int = -1) -> bool:
    """Plot vertical profile of wind speed and components.

    Saves to output_path. Returns True on success.
    """
    data = extract_profile_data(wrfout_path, time_index)
    if data is None:
        print(f"Cannot read {wrfout_path}")
        return False

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        _save_text_profile(data, output_path.replace(".png", ".txt"))
        return True

    fig, axes = plt.subplots(1, 2, figsize=(10, 8), sharey=True)

    hgt = data.get("height_km", list(range(data["levels"])))

    # Left: wind speed
    if "U" in data and "V" in data:
        u = np.array(data["U"])
        v = np.array(data["V"])
        ws = np.sqrt(u**2 + v**2)

        axes[0].plot(ws, hgt, "b-", linewidth=2, label="Wind Speed")
        axes[0].plot(u, hgt, "r--", linewidth=1, alpha=0.5, label="U")
        axes[0].plot(v, hgt, "g--", linewidth=1, alpha=0.5, label="V")
        axes[0].set_xlabel("Wind Speed (m/s)")
        axes[0].legend(loc="lower right")
        axes[0].grid(True, alpha=0.3)

    # Right: wind direction
    if "U" in data and "V" in data:
        wdir = np.degrees(np.arctan2(np.array(data["U"]), np.array(data["V"]))) % 360
        axes[1].plot(wdir, hgt, "k-", linewidth=2)
        axes[1].set_xlabel("Wind Direction (deg)")
        axes[1].set_xlim(0, 360)
        axes[1].grid(True, alpha=0.3)

    axes[0].set_ylabel("Height (km)")
    axes[0].set_ylim(hgt[0] if isinstance(hgt, list) else float(hgt[0]),
                     hgt[-1] if isinstance(hgt, list) else float(hgt[-1]))
    plt.suptitle(f"Vertical Wind Profile\nDomain center ({data['grid']})")
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    return True


def plot_temperature_profile(wrfout_path: str, output_path: str,
                             time_index: int = -1) -> bool:
    """Plot vertical temperature and humidity profile."""
    data = extract_profile_data(wrfout_path, time_index)
    if data is None:
        return False

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        _save_text_profile(data, output_path.replace(".png", ".txt"))
        return True

    fig, axes = plt.subplots(1, 2, figsize=(10, 8), sharey=True)

    hgt = data.get("height_km", list(range(data["levels"])))

    # Left: temperature
    if "T" in data:
        t = np.array(data["T"])
        axes[0].plot(t, hgt, "r-", linewidth=2)
        axes[0].set_xlabel("Temperature (K)")
        axes[0].grid(True, alpha=0.3)

        # Dry adiabatic lapse rate reference (9.8 K/km)
        if hgt and len(hgt) > 1:
            t0 = t[0]
            z_km = np.array(hgt)
            t_adiabatic = t0 - 9.8 * (z_km - z_km[0])
            axes[0].plot(t_adiabatic, hgt, "k--", linewidth=1, alpha=0.3,
                        label="Dry adiabatic")
            axes[0].legend()

    # Right: specific humidity
    if "QVAPOR" in data:
        qv = np.array(data["QVAPOR"])
        axes[1].plot(qv, hgt, "b-", linewidth=2)
        axes[1].set_xlabel("Specific Humidity (g/kg)")
        axes[1].grid(True, alpha=0.3)

    axes[0].set_ylabel("Height (km)")
    plt.suptitle(f"Vertical Temperature & Humidity Profile\nDomain center ({data['grid']})")
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    return True


def _has_var(ds, name: str) -> bool:
    try:
        return name in ds.variables or name in ds
    except Exception:
        return False


def _read_1d_profile(ds, var: str, t_idx: int, cx: int, cy: int):
    try:
        v = ds[var]
        return v[t_idx, :, cy, cx].values
    except Exception:
        return v[t_idx, :, cy, cx]


def _close(ds):
    try:
        ds.close()
    except Exception:
        pass


def _save_text_profile(data: dict, output_path: str):
    """Text fallback when matplotlib is unavailable."""
    lines = [f"Vertical Profile (grid {data['grid']}, {data['levels']} levels)"]
    lines.append(f"T mean: {data.get('T_mean', '?')} K")
    lines.append(f"U mean: {data.get('U_mean', '?')} m/s")
    lines.append(f"V mean: {data.get('V_mean', '?')} m/s")
    lines.append("")
    if "T" in data and "U" in data and "V" in data:
        lines.append(f"{'Level':>6} {'Height(km)':>10} {'T(K)':>8} {'U(m/s)':>8} {'V(m/s)':>8}")
        hgt = data.get("height_km", list(range(len(data["T"]))))
        for i, (t, u, v) in enumerate(zip(data["T"], data["U"], data["V"])):
            h = hgt[i] if i < len(hgt) else "?"
            lines.append(f"{i:>6} {h:>10.2f} {t:>8.1f} {u:>8.2f} {v:>8.2f}")
    Path(output_path).write_text("\n".join(lines))
