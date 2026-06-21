"""WRF spatial field plots — 2D maps of key variables.

Usage:
    from app.postprocessing.spatial import plot_t2_map, plot_wind_map
"""

from __future__ import annotations

from pathlib import Path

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


def plot_t2_map(wrfout_path: str, output_path: str,
                time_index: int = -1,
                title: str = "2m Temperature") -> bool:
    """Plot T2 spatial map at a specific time for a single domain."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import cartopy.crs as ccrs
        import cartopy.feature as cfeature
        _has_cartopy = True
    except ImportError:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        _has_cartopy = False

    ds = _get_dataset(wrfout_path)
    if ds is None:
        return False

    try:
        t2 = ds["T2"][time_index, :, :].astype(np.float64)

        # Get lat/lon
        has_latlon = "XLAT" in ds.variables and "XLONG" in ds.variables
        if has_latlon:
            lat = ds["XLAT"][time_index, :, :].astype(np.float64)
            lon = ds["XLONG"][time_index, :, :].astype(np.float64)

        fig, ax = plt.subplots(figsize=(10, 8),
                               subplot_kw={"projection": ccrs.PlateCarree()} if _has_cartopy else {})

        if _has_cartopy and has_latlon:
            ax.add_feature(cfeature.COASTLINE, linewidth=0.5)
            ax.add_feature(cfeature.BORDERS, linewidth=0.3)
            im = ax.pcolormesh(lon, lat, t2, cmap="RdYlBu_r",
                              transform=ccrs.PlateCarree())
            gl = ax.gridlines(draw_labels=True, linewidth=0.3, alpha=0.5)
            gl.top_labels = False
            gl.right_labels = False
        elif has_latlon:
            im = ax.pcolormesh(lon, lat, t2, cmap="RdYlBu_r", shading="auto")
        else:
            im = ax.imshow(t2, cmap="RdYlBu_r", origin="lower", aspect="auto")

        cbar = plt.colorbar(im, ax=ax, shrink=0.8)
        cbar.set_label("Temperature (K)")

        # Mark domain center
        if has_latlon:
            cx = float(np.mean(lon))
            cy = float(np.mean(lat))
            ax.plot(cx, cy, "k+", markersize=10, markeredgewidth=2)

        ax.set_title(f"{title}\n(grid {t2.shape[1]}x{t2.shape[0]}, time index {time_index})")
        plt.tight_layout()
        plt.savefig(output_path, dpi=150)
        plt.close()
        _close(ds)
        return True

    except Exception as e:
        _close(ds)
        print(f"plot_t2_map error: {e}")
        return False


def plot_wind_map(wrfout_path: str, output_path: str,
                  time_index: int = -1,
                  title: str = "10m Wind Field",
                  skip: int = 2) -> bool:
    """Plot 10m wind vectors over a T2 background map."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import cartopy.crs as ccrs
        import cartopy.feature as cfeature
        _has_cartopy = True
    except ImportError:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        _has_cartopy = False

    ds = _get_dataset(wrfout_path)
    if ds is None:
        return False

    try:
        t2 = ds["T2"][time_index, :, :].astype(np.float64)
        u10 = ds["U10"][time_index, :, :].astype(np.float64)
        v10 = ds["V10"][time_index, :, :].astype(np.float64)

        has_latlon = "XLAT" in ds.variables and "XLONG" in ds.variables
        if has_latlon:
            lat = ds["XLAT"][time_index, :, :].astype(np.float64)
            lon = ds["XLONG"][time_index, :, :].astype(np.float64)

        fig, ax = plt.subplots(figsize=(10, 8),
                               subplot_kw={"projection": ccrs.PlateCarree()} if _has_cartopy else {})

        if _has_cartopy and has_latlon:
            ax.add_feature(cfeature.COASTLINE, linewidth=0.5)
            ax.add_feature(cfeature.BORDERS, linewidth=0.3)
            im = ax.pcolormesh(lon, lat, t2, cmap="RdYlBu_r",
                              transform=ccrs.PlateCarree(), alpha=0.9)
            gl = ax.gridlines(draw_labels=True, linewidth=0.3, alpha=0.5)
            gl.top_labels = False
            gl.right_labels = False
        elif has_latlon:
            im = ax.pcolormesh(lon, lat, t2, cmap="RdYlBu_r", shading="auto")
        else:
            im = ax.imshow(t2, cmap="RdYlBu_r", origin="lower", aspect="auto")

        cbar = plt.colorbar(im, ax=ax, shrink=0.8)
        cbar.set_label("T2 (K)")

        # Wind quiver (subsampled) — convert to numpy for indexing
        u10_np = np.asarray(u10)
        v10_np = np.asarray(v10)
        ny, nx = u10_np.shape
        y_idx = np.arange(0, ny, skip)
        x_idx = np.arange(0, nx, skip)
        u_sub = u10_np[y_idx[:, None], x_idx]
        v_sub = v10_np[y_idx[:, None], x_idx]

        if has_latlon:
            lat_np = np.asarray(lat)
            lon_np = np.asarray(lon)
            q = ax.quiver(lon_np[y_idx[:, None], x_idx], lat_np[y_idx[:, None], x_idx],
                         u_sub, v_sub,
                         transform=ccrs.PlateCarree(),
                         scale=100, width=0.003, color="black", alpha=0.7)
        else:
            q = ax.quiver(x_idx, y_idx, u_sub, v_sub,
                         scale=100, width=0.003, color="black", alpha=0.7)

        ax.quiverkey(q, 0.9, 1.02, 5, "5 m/s", labelpos="E")

        ax.set_title(f"{title}\n(grid {nx}x{ny}, time index {time_index})")
        plt.tight_layout()
        plt.savefig(output_path, dpi=150)
        plt.close()
        _close(ds)
        return True

    except Exception as e:
        _close(ds)
        print(f"plot_wind_map error: {e}")
        return False


def plot_diff_map(wrfout_a: str, wrfout_b: str, output_path: str,
                  var: str = "T2", time_index: int = -1,
                  title: str = "Difference Map") -> bool:
    """Plot difference map between two wrfout files (e.g. Trial 1 - Trial 0)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    ds_a = _get_dataset(wrfout_a)
    ds_b = _get_dataset(wrfout_b)
    if ds_a is None or ds_b is None:
        return False

    try:
        field_a = ds_a[var][time_index, :, :].astype(np.float64)
        field_b = ds_b[var][time_index, :, :].astype(np.float64)
        diff = field_b - field_a

        has_latlon = "XLAT" in ds_a.variables and "XLONG" in ds_a.variables

        fig, ax = plt.subplots(figsize=(8, 6))

        if has_latlon:
            lat = ds_a["XLAT"][time_index, :, :].astype(np.float64)
            lon = ds_a["XLONG"][time_index, :, :].astype(np.float64)
            im = ax.pcolormesh(lon, lat, diff, cmap="RdBu_r", shading="auto")
        else:
            im = ax.imshow(diff, cmap="RdBu_r", origin="lower", aspect="auto")

        cbar = plt.colorbar(im, ax=ax)
        cbar.set_label(f"{var} Difference")

        # Zero line
        vmax = max(abs(float(np.nanmin(diff))), abs(float(np.nanmax(diff))))
        im.set_clim(-vmax, vmax)

        ax.set_title(f"{title} — {var} (Trial B - Trial A)")
        plt.tight_layout()
        plt.savefig(output_path, dpi=150)
        plt.close()
        _close(ds_a)
        _close(ds_b)
        return True

    except Exception as e:
        print(f"plot_diff_map error: {e}")
        return False


def _close(ds):
    try:
        ds.close()
    except Exception:
        pass
