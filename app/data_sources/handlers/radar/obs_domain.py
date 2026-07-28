"""WRF observational-nudging ``OBS_DOMAIN`` reader and writer.

The layout mirrors ``share/wrf_fddaobs_in.F`` in WRF:

1. observation time (A14)
2. latitude and longitude
3. station id and station name
4. platform/source metadata and level count
5. one FORMAT 104 line per profiler level
"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path
from typing import Any

_MISSING = -888888.0
_EARTH_RELATIVE_WIND_QC = 129.0


def _valid(value: float) -> bool:
    return math.isfinite(value) and value != _MISSING


def _f11_3(value: float) -> str:
    if not _valid(value):
        value = _MISSING
    return f"{value:11.3f}"


def _pair(value: float, qc: float) -> str:
    return f"{_f11_3(value)} {_f11_3(qc)} "


def _format_profiler_report(report: dict[str, Any], station_id: str) -> list[str]:
    timestamp = report["timestamp"]
    if not isinstance(timestamp, datetime):
        raise ValueError("OBS_DOMAIN report timestamp must be datetime")

    levels = report.get("levels", [])
    if not levels:
        raise ValueError("OBS_DOMAIN report has no levels")

    lines = [
        f" {timestamp.strftime('%Y%m%d%H%M%S')}",
        f"  {float(report['lat']):9.4f} {float(report['lon']):9.4f}",
        f"  {station_id[:40]:<40}   {' PROFILER'[:40]:<40}",
        (
            f"  {'FM-35 PROFILER':<16}  {'CDWL':<16}  "
            f"{float(report['elevation']):8.0f}  {'T':>4}  {'F':>4}  {len(levels):5d}"
        ),
    ]

    for level in levels:
        pressure_hpa = float(level.get("pressure_hpa", _MISSING))
        height_msl = float(level.get("height_msl", _MISSING))
        u = float(level.get("u", _MISSING))
        v = float(level.get("v", _MISSING))
        if not all(_valid(value) for value in (pressure_hpa, height_msl, u, v)):
            raise ValueError("OBS_DOMAIN profiler level lacks pressure, height, u, or v")

        # WRF reads pressure in Pa and converts it to kPa internally.
        lines.append(
            " "
            + _pair(pressure_hpa * 100.0, 0.0)
            + _pair(height_msl, 0.0)
            + _pair(_MISSING, _MISSING)
            + _pair(u, _EARTH_RELATIVE_WIND_QC)
            + _pair(v, _EARTH_RELATIVE_WIND_QC)
            + _pair(_MISSING, _MISSING)
        )
    return lines


def write_obs_domain(
    path: str | Path,
    domain: int,
    reports: list[dict[str, Any]],
    station_id: str = "CDWL",
) -> dict[str, Any]:
    """Write one or more wind-profiler reports to ``OBS_DOMAIN{domain}01``."""
    if domain < 1:
        raise ValueError("domain must be >= 1")
    if not reports:
        raise ValueError("no reports to write")

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for report in sorted(reports, key=lambda item: item["timestamp"]):
        lines.extend(_format_profiler_report(report, str(report.get("station_id") or station_id)))
    output.write_text("\n".join(lines) + "\n", encoding="ascii")

    validation = validate_obs_domain(output)
    if not validation["valid"]:
        raise ValueError(f"invalid OBS_DOMAIN output: {validation['errors']}")
    validation.update({
        "file": str(output.resolve()),
        "domain": domain,
        "format": "WRF OBS_DOMAIN profiler",
        "station": {
            "lat": float(reports[0]["lat"]),
            "lon": float(reports[0]["lon"]),
            "elevation_m": float(reports[0]["elevation"]),
        },
        "station_count": len({
            (
                str(report.get("station_id") or station_id),
                round(float(report["lat"]), 6),
                round(float(report["lon"]), 6),
            )
            for report in reports
        }),
    })
    return validation


def validate_obs_domain(path: str | Path) -> dict[str, Any]:
    """Validate record boundaries, timestamps, counts, pressure, and wind QC."""
    source = Path(path)
    errors: list[str] = []
    try:
        lines = source.read_text(encoding="ascii").splitlines()
    except Exception as exc:
        return {"valid": False, "errors": [str(exc)], "num_reports": 0, "num_levels": 0}

    index = 0
    reports = 0
    levels_total = 0
    while index < len(lines):
        if index + 3 >= len(lines):
            errors.append(f"report {reports + 1}: incomplete four-line header")
            break
        try:
            datetime.strptime(lines[index][1:15], "%Y%m%d%H%M%S")
            lat_lon = lines[index + 1].split()
            float(lat_lon[0])
            float(lat_lon[1])
            header = lines[index + 3].split()
            level_count = int(header[-1])
            is_sounding = header[-3].upper().startswith("T")
        except (ValueError, IndexError) as exc:
            errors.append(f"report {reports + 1}: malformed header ({exc})")
            break
        if not is_sounding:
            errors.append(f"report {reports + 1}: profiler must be marked as sounding")
        if level_count <= 0 or index + 4 + level_count > len(lines):
            errors.append(f"report {reports + 1}: invalid level count {level_count}")
            break

        for offset in range(level_count):
            fields = lines[index + 4 + offset].split()
            if len(fields) != 12:
                errors.append(
                    f"report {reports + 1} level {offset + 1}: expected 12 numeric fields, got {len(fields)}"
                )
                continue
            try:
                values = [float(value) for value in fields]
            except ValueError:
                errors.append(f"report {reports + 1} level {offset + 1}: non-numeric field")
                continue
            if values[0] <= 8000.0:
                errors.append(f"report {reports + 1} level {offset + 1}: pressure is not in Pa")
            if values[7] != _EARTH_RELATIVE_WIND_QC or values[9] != _EARTH_RELATIVE_WIND_QC:
                errors.append(f"report {reports + 1} level {offset + 1}: wind QC must be 129")

        reports += 1
        levels_total += level_count
        index += 4 + level_count

    return {
        "valid": not errors and reports > 0 and index == len(lines),
        "errors": errors,
        "num_reports": reports,
        "num_levels": levels_total,
        "num_valid": levels_total if not errors else 0,
    }
