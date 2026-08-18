"""NamelistRenderer — template-based WRF/PALM configuration generator.

Loads template files from config/templates/, replaces {{ placeholders }}
with values from NamelistRequest + derived geometry, outputs 5 config files.

Template files:
  config/templates/namelist.wps.tmpl
  config/templates/namelist.input.tmpl
  config/templates/palmpy.ini.tmpl
  config/templates/wrf4palm.ini.tmpl
  config/templates/palm_p3d.tmpl

If a template file is missing, falls back to the original f-string rendering
(embedded in the _render_*_fallback methods).
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.services.namelist_schemas import NamelistRequest, NamelistResult

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent.parent / "config" / "templates"

TEMPLATE_FILES = {
    "wps": "namelist.wps.tmpl",
    "input": "namelist.input.tmpl",
    "palmpy": "palmpy.ini.tmpl",
    "wrf4palm": "wrf4palm.ini.tmpl",
    "palm": "palm_p3d.tmpl",
}


class NamelistRenderer:
    """Generate WPS/WRF/PALMPY/WRF4PALM/PALM configuration files."""

    def __init__(self, template_dir: str | None = None):
        self._template_dir = Path(template_dir) if template_dir else _TEMPLATE_DIR
        self._templates: dict[str, str] = {}

    def render(self, payload: NamelistRequest) -> NamelistResult:
        start_dt = self._parse_datetime(payload.simulation_start)
        end_dt = self._parse_datetime(payload.simulation_end)
        if end_dt <= start_dt:
            raise ValueError("simulation_end must be later than simulation_start")

        derived = self._derive_case(payload, start_dt, end_dt)
        vars_dict = self._build_vars(payload, derived, start_dt, end_dt)

        namelist_wps = self._render_template_impl("wps", vars_dict)
        namelist_input = self._render_template_impl("input", vars_dict)
        palmpy_ini = self._render_template_impl("palmpy", vars_dict)
        wrf4palm_ini = self._render_template_impl("wrf4palm", vars_dict)
        palm_p3d = self._render_template_impl("palm", vars_dict)

        return NamelistResult(
            project_slug=derived["project_slug"],
            namelist_wps=namelist_wps,
            namelist_input=namelist_input,
            namelist_palmpy=palmpy_ini,
            namelist_wrf4palm=wrf4palm_ini,
            namelist_palm=palm_p3d,
            derived=derived,
        )

    # ── template loading ──────────────────────────────────────────────

    def _load_template(self, key: str) -> str:
        if key in self._templates:
            return self._templates[key]
        filename = TEMPLATE_FILES.get(key)
        if not filename:
            raise ValueError(f"Unknown template key: {key}")
        path = self._template_dir / filename
        if path.exists():
            content = path.read_text(encoding="utf-8")
        else:
            content = self._fallback_template(key)
        self._templates[key] = content
        return content

    def _render_template_impl(self, key: str, vars_dict: dict[str, str]) -> str:
        template = self._load_template(key)
        result = template
        for var_name, var_value in vars_dict.items():
            placeholder = "{{ " + var_name + " }}"
            result = result.replace(placeholder, str(var_value))
        # Report any unresolved placeholders
        unresolved = re.findall(r'\{\{\s*(\w+)\s*\}\}', result)
        if unresolved:
            import sys
            print(f"[renderer] WARNING: unresolved placeholders in {key}: {unresolved}", file=sys.stderr)
        return result

    # ── variable dict builder ─────────────────────────────────────────

    def _build_vars(self, p: NamelistRequest, d: dict, start_dt: datetime, end_dt: datetime) -> dict[str, str]:
        """Build flat variable dict for template substitution."""
        max_dom = d["wrf_domain_count"]
        F = self  # alias for static methods

        def il(vals, pad=None): return F._fmt_int_list(vals, pad)
        def fl(vals, prec=3): return F._fmt_float_list(vals, prec)
        def bl(vals): return F._fmt_bool_list(vals)
        def ql(vals): return F._fmt_quoted_list(vals)
        def ff(v, prec=3): return F._fmt_float(v, prec)

        # ── per-domain lists ──
        e_vert_list = [p.e_vert] * max_dom
        true_list = [True] * max_dom

        # Apply per_domain to physics params (if single value, expand to list)
        def _per_dom(v):
            if isinstance(v, list):
                if not v:
                    raise ValueError("per-domain namelist values cannot be empty")
                return v[:max_dom] if len(v) >= max_dom else v + [v[-1]] * (max_dom - len(v))
            return [v] * max_dom

        obs_opts = _per_dom(p.obs_nudge_opt)
        fdda_end = _per_dom(p.fdda_end)
        auxinput11_end_h = _per_dom(p.auxinput11_end_h)
        for index, enabled in enumerate(obs_opts):
            if enabled and fdda_end[index] <= 0:
                fdda_end[index] = float(d["duration_minutes"])
            if enabled and auxinput11_end_h[index] <= 0:
                auxinput11_end_h[index] = int(
                    math.ceil(float(fdda_end[index]) / 60.0)
                )

        return {
            # time_control
            "run_days": str(d["run_days"]),
            "run_hours": str(d["run_hours"]),
            "run_minutes": str(d.get("run_minutes", 0)),
            "start_year": il([start_dt.year] * max_dom),
            "start_month": il([start_dt.month] * max_dom, pad=2),
            "start_day": il([start_dt.day] * max_dom, pad=2),
            "start_hour": il([start_dt.hour] * max_dom, pad=2),
            "end_year": il([end_dt.year] * max_dom),
            "end_month": il([end_dt.month] * max_dom, pad=2),
            "end_day": il([end_dt.day] * max_dom, pad=2),
            "end_hour": il([end_dt.hour] * max_dom, pad=2),
            "interval_seconds": str(p.forcing_interval_seconds),
            "input_from_file": bl(true_list),
            "history_interval": il(d["history_interval_minutes"]),
            "frames_per_outfile": il([p.history_frames_per_file] * max_dom),
            "restart_interval": str(p.forcing_interval_seconds),
            "auxinput11_interval": il(_per_dom(p.auxinput11_interval)),
            "auxinput11_end_h": il(auxinput11_end_h),
            "io_form_auxinput11": str(p.io_form_auxinput11),
            "io_form_history": str(p.io_form_history),
            # domains
            "time_step": str(d["time_step"]),
            "i_parent_start": il(d["i_parent_start_list"]),
            "j_parent_start": il(d["j_parent_start_list"]),
            "e_we": il(d["e_we_list"]),
            "e_sn": il(d["e_sn_list"]),
            "max_dom": str(max_dom),
            "e_vert": il(e_vert_list),
            "dzbot": ff(p.dzbot, 1),
            "dzstretch_s": ff(p.dzstretch_s, 2),
            "vert_refine_method": str(p.vert_refine_method),
            "p_top_requested": str(p.p_top_requested),
            "num_metgrid_levels": str(p.num_metgrid_levels),
            "num_metgrid_soil_levels": str(p.num_metgrid_soil_levels),
            "dx": il(d["dx_list"]),
            "dy": il(d["dy_list"]),
            "grid_id": il(d["grid_id_list"]),
            "parent_id": il(d["parent_id_list"]),
            "parent_grid_ratio": il(d["parent_grid_ratio_list"]),
            "parent_time_step_ratio": il(d["parent_time_step_ratio_list"]),
            # physics
            "mp_physics": il(_per_dom(p.mp_physics)),
            "cu_physics": il(_per_dom(p.cu_physics)),
            "ra_lw_physics": il(_per_dom(p.ra_lw_physics)),
            "ra_sw_physics": il(_per_dom(p.ra_sw_physics)),
            "bl_pbl_physics": il(_per_dom(p.bl_pbl_physics)),
            "sf_sfclay_physics": il(_per_dom(p.sf_sfclay_physics)),
            "sf_surface_physics": il(_per_dom(p.sf_surface_physics)),
            "sf_urban_physics": il(_per_dom(p.sf_urban_physics)),
            "radt": il(_per_dom(p.radt)),
            "bldt": il(_per_dom(p.bldt)),
            "cudt": il(_per_dom(p.cudt)),
            "icloud": str(p.icloud),
            "num_land_cat": str(p.num_land_cat),
            "chem_opt": str(p.chem_opt),
            "isfflx": str(p.isfflx),
            "ifsnow": str(p.ifsnow),
            "surface_input_source": str(p.surface_input_source),
            "num_soil_layers": str(p.num_soil_layers),
            "gwd_opt": il(_per_dom(p.gwd_opt)),
            "shcu_physics": il(_per_dom(p.shcu_physics)),
            "mp_zero_out": str(p.mp_zero_out),
            "cu_rad_feedback": ".true." if p.cu_rad_feedback else ".false.",
            "sf_ocean_physics": str(p.sf_ocean_physics),
            "bl_mynn_edmf": str(p.bl_mynn_edmf),
            # dynamics
            "diff_opt": il(_per_dom(p.diff_opt)),
            "km_opt": il(_per_dom(p.km_opt)),
            "diff_6th_opt": il(_per_dom(p.diff_6th_opt)),
            "diff_6th_factor": fl(_per_dom(p.diff_6th_factor), 2),
            "damp_opt": str(p.damp_opt),
            "zdamp": fl(_per_dom(p.zdamp), 1),
            "dampcoef": fl(_per_dom(p.dampcoef), 1),
            "khdif": il(_per_dom(p.khdif)),
            "kvdif": il(_per_dom(p.kvdif)),
            "non_hydrostatic": bl(true_list),
            "moist_adv_opt": il(_per_dom(p.moist_adv_opt)),
            "scalar_adv_opt": il(_per_dom(p.scalar_adv_opt)),
            "gwd_opt_dyn": il(_per_dom(p.gwd_opt_dyn)),
            # fdda
            "obs_nudge_opt": il(obs_opts),
            "fdda_start": fl(_per_dom(p.fdda_start), 1),
            "fdda_end": fl(fdda_end, 1),
            "obs_nudge_wind": il(_per_dom(p.obs_nudge_wind)),
            "obs_coef_wind": fl(_per_dom(p.obs_coef_wind), 6),
            "obs_nudge_temp": il(_per_dom(p.obs_nudge_temp)),
            "obs_nudge_mois": il(_per_dom(p.obs_nudge_mois)),
            "obs_rinxy": fl(_per_dom(p.obs_rinxy), 1),
            "obs_rinsig": ff(p.obs_rinsig, 1),
            "obs_twindo": fl(_per_dom(p.obs_twindo), 4),
            "max_obs": str(p.max_obs),
            "obs_ionf": il(_per_dom(p.obs_ionf)),
            "obs_idynin": il(_per_dom(p.obs_idynin)),
            "obs_dtramp": fl(_per_dom(p.obs_dtramp), 1),
            "obs_ipf_in4dob": ".true." if p.obs_ipf_in4dob else ".false.",
            "obs_ipf_errob": ".true." if p.obs_ipf_errob else ".false.",
            "obs_ipf_nudob": ".true." if p.obs_ipf_nudob else ".false.",
            # wps
            "start_date": ql([self._format_wps_datetime(start_dt)] * max_dom),
            "end_date": ql([self._format_wps_datetime(end_dt)] * max_dom),
            "geog_data_res": ql(["default"] * max_dom),
            "dx_wps": str(p.wrf_outer_dx_m),
            "dy_wps": str(p.wrf_outer_dx_m),
            "map_proj": p.map_proj,
            "ref_lat": ff(p.ref_lat),
            "ref_lon": ff(p.ref_lon),
            "truelat1": ff(p.truelat1),
            "truelat2": ff(p.truelat2),
            "stand_lon": ff(p.stand_lon),
            "geog_data_path": p.geog_data_path,
            # palmpy
            "project_slug": d["project_slug"],
            "totaldomains": str(getattr(p, "totaldomains", "1")),
            "origin_time": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "palmpy_mapdialect": p.palmpy_mapdialect,
            "palmpy_source_landuse_field": p.palmpy_source_landuse_field,
            "palmpy_source_pavement_field": p.palmpy_source_pavement_field,
            "veg_height_bot": ff(p.palmpy_veg_height_bot, 1),
            "rotation_angle": ff(p.palmpy_rotation_angle, 1),
            "set_vmag": str(p.palmpy_set_vmag),
            "palmpy_simtime": f"{float(d['palmpy_simtime_seconds']):.1f}",
            "palmpy_module_path": p.palmpy_module_path,
            "palmpy_input_dir": p.palmpy_input_dir,
            "palmpy_output_dir": p.palmpy_output_dir,
            "palmpy_tmp_dir": p.palmpy_tmp_dir,
            "palmpy_input_crs_epsg": str(p.palmpy_input_crs_epsg),
            "palmpy_dhm_file": p.palmpy_dhm_file,
            "palmpy_landuse_file": p.palmpy_landuse_file,
            "palmpy_tree_file": p.palmpy_tree_file,
            "palmpy_pavement_file": p.palmpy_pavement_file,
            "palmpy_building_file": p.palmpy_building_file,
            "palm_width_m": str(d["palm_width_m"]),
            "palm_height_m": str(d["palm_height_m"]),
            "palmpy_origin_x": ff(p.palmpy_origin_x, 3),
            "palmpy_origin_y": ff(p.palmpy_origin_y, 3),
            "palm_zmax": str(d["palm_zmax"]),
            "palm_dx_m": str(p.palm_dx_m),
            "palm_dy_m": str(p.palm_dy_m),
            "palm_dz_m": ff(p.palm_dz_m, 3),
            "enable_terrain": self._fmt_python_bool(p.palmpy_enable_terrain),
            "enable_landcover": self._fmt_python_bool(p.palmpy_enable_landcover),
            "enable_pavement": self._fmt_python_bool(p.palmpy_enable_pavement),
            "enable_canopy": self._fmt_python_bool(p.palmpy_enable_canopy),
            "enable_buildings_2d": self._fmt_python_bool(p.palmpy_enable_buildings_2d),
            "enable_buildings_3d": self._fmt_python_bool(p.palmpy_enable_buildings_3d),
            "bulkvegclass": "3",
            "bulkpavclass": "1",
            # wrf4palm
            "wrf4palm_geostrophic": p.wrf4palm_geostrophic,
            "palm_proj": f"EPSG:{p.palmpy_input_crs_epsg}" if p.palmpy_input_crs_epsg else "",
            "center_lat": ff(p.center_lat, 6),
            "center_lon": ff(p.center_lon, 6),
            "wrf4palm_nx": str(d["wrf4palm_nx"]),
            "wrf4palm_ny": str(d["wrf4palm_ny"]),
            "palm_nz": str(p.palm_nz),
            "palm_z_origin": ff(p.palm_z_origin, 3),
            "dz_stretch_factor": ff(p.palm_dz_stretch_factor, 3),
            "dz_stretch_level": ff(p.palm_dz_stretch_level, 3),
            "dz_max": ff(p.palm_dz_max, 3),
            "wrf_output_path": p.wrf_output_path,
            "wrf_output_pattern": p.wrf_output_pattern,
            "wrf_start_year": str(start_dt.year),
            "wrf_start_month": str(start_dt.month),
            "wrf_start_day": str(start_dt.day),
            "wrf_start_hour": str(start_dt.hour),
            "wrf_end_year": str(end_dt.year),
            "wrf_end_month": str(end_dt.month),
            "wrf_end_day": str(end_dt.day),
            "wrf_end_hour": str(end_dt.hour),
            "dynamic_ts": f"{max(float(p.dynamic_ts_seconds), float(d.get('history_interval_wrf_minutes', 60)) * 60.0):.1f}",
            "dz_soil": p.soil_layer_thicknesses,
            "soil_moisture_default": ff(p.soil_moisture_default, 3),
            # palm p3d
            "palm_nx": str(d["palm_nx"]),
            "palm_ny": str(d["palm_ny"]),
            "palm_fft_method": p.palm_fft_method,
            "roughness_length": ff(p.palm_roughness_length, 1),
            "origin_date_time": f"{start_dt.strftime('%Y-%m-%d %H:%M:%S')} {d['timezone_suffix']}",
            "duration_seconds": str(d["duration_seconds"]),
            "output_dt": f"{float(p.palm_output_interval_seconds):.1f}",
            "avg_dt": f"{min(float(p.palm_averaging_interval_seconds), float(p.palm_output_interval_seconds)):.1f}",
            "data_output_pr": p.palm_data_output_pr,
            "data_output": p.palm_data_output,
            "radiation_scheme": p.palm_radiation_scheme,
            "albedo_type": str(p.palm_albedo_type),
            "constant_albedo": ".T." if p.palm_constant_albedo else ".F.",
            "surface_type": p.palm_surface_type,
            "vegetation_type": str(p.palm_vegetation_type),
            "soil_type": str(p.palm_soil_type),
            "conserve_water_content": ".T." if p.palm_conserve_water_content else ".F.",
            "building_type": str(p.palm_building_type) if p.palm_building_type else "1",
        }

    # ── template fallback (when .tmpl file missing) ────────────────────

    @staticmethod
    def _fallback_template(key: str) -> str:
        """Return embedded default template string for the given key."""
        templates = {
            "wps": _FALLBACK_WPS,
            "input": _FALLBACK_INPUT,
            "palmpy": _FALLBACK_PALMPY,
            "wrf4palm": _FALLBACK_WRF4PALM,
            "palm": _FALLBACK_PALM,
        }
        return templates.get(key, "")

    # ── geometry derivation (unchanged) ────────────────────────────────

    def _derive_case(self, p: NamelistRequest, start_dt: datetime, end_dt: datetime) -> dict:
        duration_seconds = int((end_dt - start_dt).total_seconds())
        duration_minutes = duration_seconds / 60.0
        duration_hours = max(1, math.ceil(duration_seconds / 3600))
        duration_days = duration_seconds // 86400
        duration_hours_remainder = (duration_seconds % 86400) // 3600
        duration_minutes_remainder = (duration_seconds % 3600) // 60

        target_cells_x = math.ceil(p.target_width_m / p.palm_dx_m)
        target_cells_y = math.ceil(p.target_height_m / p.palm_dy_m)
        palm_buffer_x = max(math.ceil(target_cells_x * p.palm_buffer_ratio), p.palm_buffer_cells)
        palm_buffer_y = max(math.ceil(target_cells_y * p.palm_buffer_ratio), p.palm_buffer_cells)
        palm_cells_x = self._adjust_palm_cell_count(
            target_cells_x + palm_buffer_x * 2, p.palm_fft_method, p.palm_psolver
        )
        palm_cells_y = self._adjust_palm_cell_count(
            target_cells_y + palm_buffer_y * 2, p.palm_fft_method, p.palm_psolver
        )
        palm_width_m = palm_cells_x * p.palm_dx_m
        palm_height_m = palm_cells_y * p.palm_dy_m
        palm_nx = palm_cells_x - 1
        palm_ny = palm_cells_y - 1
        palm_zmax = int(round(p.palm_nz * p.palm_dz_m))

        ratio = p.wrf_parent_grid_ratio
        dx_list = [p.wrf_outer_dx_m]
        while len(dx_list) < p.wrf_max_domain_count:
            next_dx = int(round(dx_list[-1] / ratio))
            if next_dx < p.wrf_inner_dx_target_m:
                break
            dx_list.append(next_dx)
            if next_dx == p.wrf_inner_dx_target_m:
                break
        wrf_inner_dx_actual = dx_list[-1]
        max_dom = len(dx_list)

        inner_required_width = math.ceil(palm_width_m * (1 + p.wrf_inner_buffer_ratio * 2))
        inner_required_height = math.ceil(palm_height_m * (1 + p.wrf_inner_buffer_ratio * 2))
        # Inner domain: tight fit to target, with nesting constraint (e_we-1 must be multiple of ratio)
        target_x = max(math.ceil(inner_required_width / wrf_inner_dx_actual), 10)
        target_y = max(math.ceil(inner_required_height / wrf_inner_dx_actual), 10)
        inner_pts_x = self._round_up_to_nesting(target_x, ratio) + 1
        inner_pts_y = self._round_up_to_nesting(target_y, ratio) + 1
        # All domains: inner is tight, outer fixed at ~100 points for weather forcing
        outer_pts = 100
        outer_pts = self._round_up_to_nesting(outer_pts - 1, ratio) + 1
        e_we = [outer_pts] * (max_dom - 1) + [inner_pts_x]
        e_sn = [outer_pts] * (max_dom - 1) + [inner_pts_y]

        parent_id = [1] + list(range(1, max_dom))
        grid_id = list(range(1, max_dom + 1))
        parent_grid_ratio = [1] + [ratio] * (max_dom - 1)
        parent_time_step_ratio = [1] + [ratio] * (max_dom - 1)
        i_parent_start = [1]
        j_parent_start = [1]
        for index in range(1, max_dom):
            i_parent_start.append(self._centered_parent_start(e_we[index - 1], e_we[index], ratio))
            j_parent_start.append(self._centered_parent_start(e_sn[index - 1], e_sn[index], ratio))

        time_step = self._derive_time_step(dx_list[0], dx_list)
        cu_physics = self._derive_cu_physics(dx_list, p.use_cumulus_outer)
        history_interval_minutes = max(1, p.output_interval_hours * 60)
        timezone_text = self._format_timezone_offset(start_dt, p.timezone_name)
        project_slug = self._slugify(p.project_name)

        return {
            "project_slug": project_slug,
            "duration_seconds": duration_seconds,
            "duration_minutes": duration_minutes,
            "duration_hours": duration_hours,
            "run_days": duration_days,
            "run_hours": duration_hours_remainder,
            "run_minutes": duration_minutes_remainder,
            "target_cells_x": target_cells_x,
            "target_cells_y": target_cells_y,
            "palm_buffer_cells_x": palm_buffer_x,
            "palm_buffer_cells_y": palm_buffer_y,
            "palm_cells_x": palm_cells_x,
            "palm_cells_y": palm_cells_y,
            "palm_width_m": palm_width_m,
            "palm_height_m": palm_height_m,
            "palm_nx": palm_nx,
            "palm_ny": palm_ny,
            "palm_zmax": palm_zmax,
            "wrf4palm_nx": palm_cells_x,
            "wrf4palm_ny": palm_cells_y,
            "wrf_inner_dx_actual_m": wrf_inner_dx_actual,
            "wrf_domain_count": max_dom,
            "dx_list": dx_list,
            "dy_list": dx_list[:],
            "e_we_list": e_we,
            "e_sn_list": e_sn,
            "parent_id_list": parent_id,
            "grid_id_list": grid_id,
            "parent_grid_ratio_list": parent_grid_ratio,
            "parent_time_step_ratio_list": parent_time_step_ratio,
            "i_parent_start_list": i_parent_start,
            "j_parent_start_list": j_parent_start,
            "time_step": time_step,
            "cu_physics_list": cu_physics,
            "history_interval_minutes": [history_interval_minutes] * max_dom,
            "history_interval_wrf_minutes": history_interval_minutes,
            "timezone_suffix": timezone_text,
            "palmpy_simtime_seconds": p.palmpy_simtime_seconds or duration_seconds,
            "dynamic_filename": f"{project_slug}_dynamic",
            "static_filename": f"{project_slug}_static",
            "p3d_filename": f"{project_slug}_p3d",
        }

    # ── grid math helpers ──────────────────────────────────────────────

    def _adjust_palm_cell_count(self, count: int, fft_method: str, psolver: str) -> int:
        candidate = max(2, count)
        solver = (psolver or "").strip().lower()
        fft = (fft_method or "").strip().lower()
        if solver != "poisfft":
            return candidate
        while True:
            if fft == "singleton-algorithm":
                return candidate
            if fft == "temperton-algorithm":
                if self._has_only_factors(candidate, {2, 3, 5}):
                    return candidate
            elif candidate % 2 == 0:
                return candidate
            candidate += 1

    @staticmethod
    def _has_only_factors(value: int, allowed: set[int]) -> bool:
        n = value
        for factor in sorted(allowed):
            while n % factor == 0 and n > 1:
                n //= factor
        return n == 1

    @staticmethod
    def _round_up_multiple(value: int, ratio: int) -> int:
        if ratio <= 1:
            return value
        remainder = value % ratio
        return value if remainder == 0 else value + (ratio - remainder)

    @staticmethod
    def _round_up_to_nesting(cells: int, ratio: int) -> int:
        """Round up cells to satisfy WRF nesting constraint: cells % ratio == 0."""
        if ratio <= 1:
            return cells
        return ((cells + ratio - 1) // ratio) * ratio

    @staticmethod
    def _centered_parent_start(parent_points: int, child_points: int, ratio: int) -> int:
        span_on_parent = (child_points - 1) / ratio
        return int(((parent_points - 1) - span_on_parent) / 2 + 1)

    @staticmethod
    def _derive_time_step(outer_dx: int, dx_list: list[int]) -> int:
        if outer_dx >= 27000:
            return 60
        recommended = int(round((outer_dx / 1000.0) * 6))
        if any(dx <= 1000 for dx in dx_list):
            recommended = min(recommended, 60)
        return max(1, recommended)

    @staticmethod
    def _derive_cu_physics(dx_list: list[int], use_cumulus_outer: bool) -> list[int]:
        result = []
        for idx, dx in enumerate(dx_list):
            if not use_cumulus_outer:
                result.append(0)
            elif dx >= 10000:
                result.append(1)
            elif idx == 0 and dx >= 9000:
                result.append(1)
            else:
                result.append(0)
        return result

    # ── formatting helpers ─────────────────────────────────────────────

    @staticmethod
    def _parse_datetime(value: str) -> datetime:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
        raise ValueError(f"Unsupported datetime format: {value}")

    @staticmethod
    def _format_wps_datetime(dt: datetime) -> str:
        return dt.strftime("%Y-%m-%d_%H:%M:%S")

    @staticmethod
    def _format_timezone_offset(dt: datetime, timezone_name: str) -> str:
        try:
            localized = dt.replace(tzinfo=ZoneInfo(timezone_name))
        except Exception:
            return "+00"
        offset = localized.utcoffset()
        if offset is None:
            return "+00"
        total_minutes = int(offset.total_seconds() // 60)
        sign = "+" if total_minutes >= 0 else "-"
        total_minutes = abs(total_minutes)
        hours = total_minutes // 60
        minutes = total_minutes % 60
        if minutes == 0:
            return f"{sign}{hours:02d}"
        return f"{sign}{hours:02d}:{minutes:02d}"

    @staticmethod
    def _slugify(value: str) -> str:
        text = re.sub(r"\s+", "_", value.strip().lower())
        text = re.sub(r"[^a-z0-9_一-鿿-]+", "_", text)
        return text.strip("_") or "simulation_case"

    @staticmethod
    def _fmt_int_list(values: list[int], pad: int | None = None) -> str:
        if pad:
            return ", ".join(f"{v:0{pad}d}" for v in values)
        return ", ".join(str(v) for v in values)

    @staticmethod
    def _fmt_float(value: float, precision: int = 3) -> str:
        text = f"{value:.{precision}f}"
        return text.rstrip("0").rstrip(".") if "." in text else text

    @staticmethod
    def _fmt_float_list(values: list[float], precision: int = 3) -> str:
        return ", ".join(NamelistRenderer._fmt_float(v, precision=precision) for v in values)

    @staticmethod
    def _fmt_bool_list(values: list[bool]) -> str:
        return ", ".join(".true." if v else ".false." for v in values)

    @staticmethod
    def _fmt_python_bool(value: bool) -> str:
        return "True" if value else "False"

    @staticmethod
    def _fmt_quoted_list(values: list[str]) -> str:
        return ", ".join(f"'{v}'" for v in values)


# ── Fallback templates (embedded, used when .tmpl file is missing) ─────

_FALLBACK_WPS = """\
&share
 wrf_core             = 'ARW'
 max_dom              = {{ max_dom }}
 start_date           = {{ start_date }}
 end_date             = {{ end_date }}
 interval_seconds     = {{ interval_seconds }}
 io_form_geogrid      = 2
 debug_level          = 0
/

&geogrid
 parent_id            = {{ parent_id }}
 parent_grid_ratio    = {{ parent_grid_ratio }}
 i_parent_start       = {{ i_parent_start }}
 j_parent_start       = {{ j_parent_start }}
 e_we                 = {{ e_we }}
 e_sn                 = {{ e_sn }}
 geog_data_res        = {{ geog_data_res }}
 dx                   = {{ dx_wps }}
 dy                   = {{ dy_wps }}
 map_proj             = '{{ map_proj }}'
 ref_lat              = {{ ref_lat }}
 ref_lon              = {{ ref_lon }}
 truelat1             = {{ truelat1 }}
 truelat2             = {{ truelat2 }}
 stand_lon            = {{ stand_lon }}
 geog_data_path       = '{{ geog_data_path }}'
/

&ungrib
 out_format           = 'WPS'
 prefix               = 'FILE'
/

&metgrid
 fg_name              = 'FILE'
 io_form_metgrid      = 2
/
"""

_FALLBACK_INPUT = """\
&time_control
 run_days                            = {{ run_days }},
 run_hours                           = {{ run_hours }},
 run_minutes                         = {{ run_minutes }},
 run_seconds                         = 0,
 start_year                          = {{ start_year }},
 start_month                         = {{ start_month }},
 start_day                           = {{ start_day }},
 start_hour                          = {{ start_hour }},
 end_year                            = {{ end_year }},
 end_month                           = {{ end_month }},
 end_day                             = {{ end_day }},
 end_hour                            = {{ end_hour }},
 interval_seconds                    = {{ interval_seconds }},
 input_from_file                     = {{ input_from_file }},
 history_interval                    = {{ history_interval }},
 frames_per_outfile                  = {{ frames_per_outfile }},
 restart                             = .false.,
 restart_interval                    = {{ restart_interval }},
 auxinput11_interval                 = {{ auxinput11_interval }},
 auxinput11_end_h                    = {{ auxinput11_end_h }},
 io_form_history                     = {{ io_form_history }},
 io_form_restart                     = 2,
 io_form_input                       = 2,
 io_form_boundary                    = 2,
 io_form_auxinput11                  = {{ io_form_auxinput11 }}
/

&domains
 time_step                           = {{ time_step }},
 time_step_fract_num                 = 0,
 time_step_fract_den                 = 1,
 i_parent_start                      = {{ i_parent_start }},
 j_parent_start                      = {{ j_parent_start }},
 e_we                                = {{ e_we }},
 e_sn                                = {{ e_sn }},
 max_dom                             = {{ max_dom }},
 e_vert                              = {{ e_vert }},
 dzbot                               = {{ dzbot }},
 dzstretch_s                         = {{ dzstretch_s }},
 vert_refine_method                  = {{ vert_refine_method }},
 p_top_requested                     = {{ p_top_requested }},
 num_metgrid_levels                  = {{ num_metgrid_levels }},
 num_metgrid_soil_levels             = {{ num_metgrid_soil_levels }},
 dx                                  = {{ dx }},
 dy                                  = {{ dy }},
 grid_id                             = {{ grid_id }},
 parent_id                           = {{ parent_id }},
 parent_grid_ratio                   = {{ parent_grid_ratio }},
 parent_time_step_ratio              = {{ parent_time_step_ratio }},
 feedback                            = 1,
 smooth_option                       = 0
/

&physics
 mp_physics                          = {{ mp_physics }},
 cu_physics                          = {{ cu_physics }},
 ra_lw_physics                       = {{ ra_lw_physics }},
 ra_sw_physics                       = {{ ra_sw_physics }},
 bl_pbl_physics                      = {{ bl_pbl_physics }},
 sf_sfclay_physics                   = {{ sf_sfclay_physics }},
 sf_surface_physics                  = {{ sf_surface_physics }},
 radt                                = {{ radt }},
 bldt                                = {{ bldt }},
 cudt                                = {{ cudt }},
 icloud                              = {{ icloud }},
 num_land_cat                        = {{ num_land_cat }},
 sf_urban_physics                    = {{ sf_urban_physics }},
 chem_opt                            = {{ chem_opt }},
 isfflx                              = {{ isfflx }},
 ifsnow                              = {{ ifsnow }},
 surface_input_source                = {{ surface_input_source }},
 shcu_physics                        = {{ shcu_physics }},
 mp_zero_out                         = {{ mp_zero_out }},
 cu_rad_feedback                     = {{ cu_rad_feedback }},
 sf_ocean_physics                    = {{ sf_ocean_physics }}
/

&fdda
 obs_nudge_opt        = {{ obs_nudge_opt }},
 fdda_start           = {{ fdda_start }},
 fdda_end             = {{ fdda_end }},
 obs_nudge_wind       = {{ obs_nudge_wind }},
 obs_coef_wind        = {{ obs_coef_wind }},
 obs_nudge_temp       = {{ obs_nudge_temp }},
 obs_nudge_mois       = {{ obs_nudge_mois }},
 obs_rinxy            = {{ obs_rinxy }},
 obs_rinsig           = {{ obs_rinsig }},
 obs_twindo           = {{ obs_twindo }},
 max_obs              = {{ max_obs }},
 obs_ionf             = {{ obs_ionf }},
 obs_idynin           = {{ obs_idynin }},
 obs_dtramp           = {{ obs_dtramp }},
 obs_ipf_in4dob       = {{ obs_ipf_in4dob }},
 obs_ipf_errob        = {{ obs_ipf_errob }},
 obs_ipf_nudob        = {{ obs_ipf_nudob }},
/

&dynamics
 hybrid_opt                          = 2,
 w_damping                           = 0,
 diff_opt                            = {{ diff_opt }},
 km_opt                              = {{ km_opt }},
 diff_6th_opt                        = {{ diff_6th_opt }},
 diff_6th_factor                     = {{ diff_6th_factor }},
 base_temp                           = 290.,
 damp_opt                            = {{ damp_opt }},
 zdamp                               = {{ zdamp }},
 dampcoef                            = {{ dampcoef }},
 khdif                               = {{ khdif }},
 kvdif                               = {{ kvdif }},
 non_hydrostatic                     = {{ non_hydrostatic }},
 moist_adv_opt                       = {{ moist_adv_opt }},
 scalar_adv_opt                      = {{ scalar_adv_opt }}
/

&bdy_control
 spec_bdy_width                      = 5,
 specified                           = .true.
/

&grib2
/

&namelist_quilt
 nio_tasks_per_group                 = 0,
 nio_groups                          = 1,
/
"""

_FALLBACK_PALMPY = """\
[settings]
casename        = {{ project_slug }}
origin_time     = {{ origin_time }}
totaldomains    = {{ totaldomains }}
extentsonly     = False
mapdialect      = {{ palmpy_mapdialect }}
cutorthoimg     = False
src_luse_type   = {{ palmpy_source_landuse_field }}
src_pav_type    = {{ palmpy_source_pavement_field }}
veg_height_bot  = {{ veg_height_bot }}
orthores        = 1
rotationangle   = {{ rotation_angle }}
set_vmag        = {{ set_vmag }}
simtime         = {{ palmpy_simtime }}

[paths]
modulepath          = {{ palmpy_module_path }}
inputfilepath       = {{ palmpy_input_dir }}
outpath             = {{ palmpy_output_dir }}
tmp                 = {{ palmpy_tmp_dir }}
input_crs_epsg      = {{ palmpy_input_crs_epsg }}
orthoimage          =
dhm                 = {{ palmpy_dhm_file }}
bb                  = {{ palmpy_landuse_file }}
resolvedforest      =
treerows            =
singletrees         = {{ palmpy_tree_file }}
pavementareas       = {{ palmpy_pavement_file }}
gebaeudefoots       = {{ palmpy_building_file }}
crops               =
streetsonly         =

[change_npars]
vegparchanges    =
albedoparchanges =
watparchanges    =
pavparchanges    =
soilparchanges   =
bldgparchanges   =

[domain_0]
xlen            = {{ palm_width_m }}
ylen            = {{ palm_height_m }}
xmin            = {{ palmpy_origin_x }}
ymin            = {{ palmpy_origin_y }}
zmax            = {{ palm_zmax }}
xres            = {{ palm_dx_m }}
yres            = {{ palm_dy_m }}
zres            = {{ palm_dz_m }}

doterrain       = {{ enable_terrain }}
dolandcover     = {{ enable_landcover }}
dotlmbb         = {{ enable_landcover }}
dopavedbb       = {{ enable_pavement }}
docropfields    = False
dolad           = {{ enable_canopy }}
dobuildings_2d  = {{ enable_buildings_2d }}
dobuildings_3d  = {{ enable_buildings_3d }}
dovegpars       = False
doalbedopars    = False
dostreettypes   = False
dobldgpars      = False

bulkvegclass    = {{ bulkvegclass }}
pave_alltouched = False
bulkpavclass    = {{ bulkpavclass }}

lai_forest      = 8
lai_breihe      = 10
lai_ebgebu      = 8
a_forest        = 1.3
b_forest        = 1.1
a_breihe        = 1.3
b_breihe        = 1.1
a_ebgebu        = 1.3
b_ebgebu        = 1.1
"""

_FALLBACK_WRF4PALM = """\
[case]
case_name = "{{ project_slug }}",
max_pool = 1,
geostrophic = "{{ wrf4palm_geostrophic }}",

[domain]
palm_proj = "{{ palm_proj }}",
centlat   = {{ center_lat }},
centlon   = {{ center_lon }},
nx        = {{ wrf4palm_nx }},
ny        = {{ wrf4palm_ny }},
nz        = {{ palm_nz }},
dx        = {{ palm_dx_m }},
dy        = {{ palm_dy_m }},
dz        = {{ palm_dz_m }},
z_origin  = {{ palm_z_origin }},

[stretch]
dz_stretch_factor = {{ dz_stretch_factor }},
dz_stretch_level = {{ dz_stretch_level }},
dz_max = {{ dz_max }},

[wrf]
wrf_path = "{{ wrf_output_path }}",
wrf_output = "{{ wrf_output_pattern }}",
interp_mode = "linear",
start_year = {{ wrf_start_year }},
start_month = {{ wrf_start_month }},
start_day = {{ wrf_start_day }},
start_hour = {{ wrf_start_hour }},
end_year = {{ wrf_end_year }},
end_month = {{ wrf_end_month }},
end_day = {{ wrf_end_day }},
end_hour = {{ wrf_end_hour }},
dynamic_ts = {{ dynamic_ts }},

[soil]
dz_soil = {{ dz_soil }},
msoil = {{ soil_moisture_default }},
"""

_FALLBACK_PALM = """\
!-- INITIALIZATION PARAMETER NAMELIST
!-------------------------------------------------------------------------------
 &initialization_parameters

    nx                   = {{ palm_nx }},
    ny                   = {{ palm_ny }},
    nz                   = {{ palm_nz }},

    dx                   = {{ palm_dx_m }},
    dy                   = {{ palm_dy_m }},
    dz                   = {{ palm_dz_m }},
    dz_stretch_factor    = {{ dz_stretch_factor }},
    dz_stretch_level     = {{ dz_stretch_level }},
    dz_max               = {{ dz_max }},

    constant_flux_layer  = .T.,
    fft_method           = '{{ palm_fft_method }}',
    psolver              = '{{ palm_psolver }}',
    humidity             = .T.,
    q_surface            = 0.01,
    initializing_actions = 'read_from_file set_constant_profiles',
    roughness_length     = {{ roughness_length }},
    check_realistic_q    = .FALSE.,
    origin_date_time     = '{{ origin_date_time }}',
    topography           = 'read_from_file',
    topography_grid_convention = 'cell_center',
    longitude            = {{ center_lon }},
    latitude             = {{ center_lat }},

 / ! end of inipar namelist


!-------------------------------------------------------------------------------
!-- RUNTIME PARAMETER NAMELIST
!-------------------------------------------------------------------------------
 &runtime_parameters

    end_time              = {{ duration_seconds }},
    create_disturbances   = {{ create_disturbances }},
    dt_run_control        = {{ dt_run_control }},
    dt_dots               = {{ output_dt }},
    skip_time_dopr        = 0.0,
    dt_dopr               = {{ output_dt }},
    averaging_interval_pr = {{ avg_dt }},
    dt_averaging_input_pr = 0.0,
    data_output_pr        = {{ data_output_pr }},
    dt_data_output        = {{ output_dt }},
    dt_data_output_av     = {{ output_dt }},
    averaging_interval    = {{ avg_dt }},
    dt_averaging_input    = 0.0,
    section_xy            = 0,
    data_output           = {{ data_output }},

 / ! end of d3par namelist


!-------------------------------------------------------------------------------
!-- RADIATION MODEL PARAMETER NAMELIST
!-------------------------------------------------------------------------------
  &radiation_parameters

     radiation_scheme = '{{ radiation_scheme }}',
     albedo_type = {{ albedo_type }},
     constant_albedo = {{ constant_albedo }},
     dt_radiation = {{ dt_radiation }},
     surface_reflections = .T.,
     localized_raytracing = .T.,
     nrefsteps = 3,

  /

!-------------------------------------------------------------------------------
!-- LAND SURFACE MODEL PARAMETER NAMELIST
!-------------------------------------------------------------------------------
 &land_surface_parameters

    constant_roughness     = .T.,
    aero_resist_kray       = .T.,
    surface_type           = '{{ surface_type }}',
    vegetation_type        = {{ vegetation_type }},
    soil_type              = {{ soil_type }},
    conserve_water_content = {{ conserve_water_content }},
    root_fraction          = 0.49, 0.26, 0.25, 0.0, 0.0, 0.0, 0.0, 0.0,
    soil_temperature       = 300.15, 300.0, 300.0, 300.0, 300.0, 300.0, 300.0, 300.0,
    soil_moisture          = 0.30, 0.30, 0.30, 0.30, 0.30, 0.30, 0.30, 0.30,
    deep_soil_temperature  = 300.0,

 / ! end of lsm_par namelist


!-------------------------------------------------------------------------------
!-- URBAN SURFACE MODEL PARAMETER NAMELIST
!-------------------------------------------------------------------------------
 &urban_surface_parameters

    switch_off_module = .F.,
    building_type     = {{ building_type }},

 / ! end of urban_surface_par namelist


!-------------------------------------------------------------------------------
!-- PLANT CANOPY MODEL PARAMETER NAMELIST
!-------------------------------------------------------------------------------
! &plant_canopy_parameters
!    canopy_mode       = 'read_from_file',
!    canopy_drag_coeff = 0.3,
! /
"""
