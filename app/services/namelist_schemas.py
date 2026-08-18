from __future__ import annotations

from pydantic import BaseModel, Field


class NamelistRequest(BaseModel):
    """Input parameters for WPS/WRF/PALMPY/WRF4PALM/PALM namelist generation."""

    # Project
    project_name: str = Field(default="wenjiang_station", min_length=1)
    timezone_name: str = "Asia/Shanghai"

    # Simulation time window
    simulation_start: str  # e.g. "2025-01-08 00:00:00" or ISO
    simulation_end: str

    # Geographic center
    center_lat: float = 30.71423
    center_lon: float = 103.84991
    target_width_m: int = Field(default=500, gt=0)
    target_height_m: int = Field(default=500, gt=0)

    # PALM grid
    palm_dx_m: int = Field(default=10, gt=0)
    palm_dy_m: int = Field(default=10, gt=0)
    palm_nz: int = Field(default=40, gt=0)
    palm_dz_m: float = Field(default=10.0, gt=0)
    palm_dz_stretch_factor: float = Field(default=1.0, ge=1.0)
    palm_dz_stretch_level: float = Field(default=1200.0, ge=0.0)
    palm_dz_max: float = Field(default=50.0, gt=0)
    palm_z_origin: float = 0.0
    palm_buffer_ratio: float = Field(default=0.05, ge=0.0, le=0.5)
    palm_buffer_cells: int = Field(default=5, ge=0)
    palm_fft_method: str = "fftw"
    palm_psolver: str = "poisfft"
    palm_output_interval_seconds: int = Field(default=60, gt=0)
    palm_averaging_interval_seconds: int = Field(default=60, gt=0)

    # WRF grid / nesting
    forcing_interval_seconds: int = Field(default=3600, gt=0)
    output_interval_hours: int = Field(default=1, gt=0)
    history_frames_per_file: int = Field(default=1440, gt=0)
    io_form_history: int = 2
    vert_refine_method: int = 0
    dynamic_ts_seconds: int = Field(default=1800, gt=0)
    wrf_outer_dx_m: int = Field(default=27000, gt=0)
    wrf_inner_dx_target_m: int = Field(default=1000, gt=0)
    wrf_parent_grid_ratio: int = Field(default=3, ge=2, le=5)
    wrf_inner_buffer_ratio: float = Field(default=0.10, ge=0.0, le=1.0)
    wrf_min_grid_points: int = Field(default=91, ge=31)
    wrf_max_domain_count: int = Field(default=4, ge=1, le=8)
    use_cumulus_outer: bool = True
    urban_mode: bool = True

    # Map projection
    map_proj: str = "lambert"
    ref_lat: float = 30.71423
    ref_lon: float = 103.84991
    truelat1: float = 30.71423
    truelat2: float = 30.71423
    stand_lon: float = 103.84991
    geog_data_path: str = "/home/user/Build_WRF/WPS_GEOG/geog"
    num_metgrid_levels: int = 45
    num_metgrid_soil_levels: int = 4
    e_vert: int = 40
    p_top_requested: int = 5000
    dzbot: float = 20.0
    dzstretch_s: float = 1.2

    # WRF output paths
    wrf_output_path: str = "./wrf_output/"
    wrf_output_pattern: str = "wrfout*"

    # ── WRF physics (from case_parameters, with fallback defaults) ────
    mp_physics: list[int] = [3]
    cu_physics: list[int] = [1]
    ra_lw_physics: list[int] = [1]
    ra_sw_physics: list[int] = [1]
    bl_pbl_physics: list[int] = [1]
    sf_sfclay_physics: list[int] = [1]
    sf_surface_physics: list[int] = [2]
    sf_urban_physics: list[int] = [0]
    radt: list[int] = [30]
    bldt: list[int] = [0]
    cudt: list[int] = [5]
    isfflx: int = 1
    ifsnow: int = 1
    icloud: int = 1
    num_land_cat: int = 21
    surface_input_source: int = 3
    num_soil_layers: int = 4
    gwd_opt: list[int] = [0]
    shcu_physics: list[int] = [0]
    mp_zero_out: int = 0
    cu_rad_feedback: bool = True
    sf_ocean_physics: int = 0
    bl_mynn_edmf: int = 0
    chem_opt: int = 0

    # ── WRF FDDA (观测 nudging，用于雷达数据同化) ────────────────────
    obs_nudge_opt: list[int] = [0]           # per-domain, 0=off, 1=on
    max_obs: int = 150000
    fdda_start: list[float] = [0.0]
    fdda_end: list[float] = [0.0]
    obs_nudge_wind: list[int] = [0]          # per-domain, 0=off, 1=on
    obs_coef_wind: list[float] = [0.0003]
    obs_nudge_temp: list[int] = [0]
    obs_nudge_mois: list[int] = [0]
    obs_rinxy: list[float] = [240.0]
    obs_rinsig: float = 0.005
    obs_twindo: list[float] = [0.6667]
    obs_ionf: list[int] = [2]
    obs_idynin: list[int] = [0]               # dynamic initialization ramping flag, 1=enable
    obs_dtramp: list[float] = [0.0]           # ramping duration (minutes), typically 30.0
    auxinput11_interval: list[int] = [10]     # minutes, per domain
    auxinput11_end_h: list[int] = [0]         # integer hours, per domain
    io_form_auxinput11: int = 2
    obs_ipf_in4dob: bool = True
    obs_ipf_errob: bool = True
    obs_ipf_nudob: bool = True

    # ── WRF dynamics ──────────────────────────────────────────────────
    diff_opt: list[int] = [1]
    km_opt: list[int] = [4]
    diff_6th_opt: list[int] = [0]
    diff_6th_factor: list[float] = [0.12]
    damp_opt: int = 3
    zdamp: list[float] = [5000.0]
    dampcoef: list[float] = [0.2]
    khdif: list[int] = [0]
    kvdif: list[int] = [0]
    moist_adv_opt: list[int] = [1]
    scalar_adv_opt: list[int] = [1]
    gwd_opt_dyn: list[int] = [0]

    # ── PALM physics (from case_parameters, with fallback defaults) ───
    palm_vegetation_type: int = 2
    palm_soil_type: int = 3
    palm_surface_type: str = "read_from_file"
    palm_radiation_scheme: str = "rrtmg"
    palm_albedo_type: int = 5
    palm_constant_albedo: bool = False
    palm_cloud_physics: bool = False
    palm_cloud_scheme: str = "sgs"
    palm_building_type: int = 1
    palm_roughness_length: float = 0.1
    palm_conserve_water_content: bool = True
    palm_data_output: str = "u',  'u_av', 'v',  'v_av', 'w',  'w_av', 'theta', 'theta_av'"
    palm_data_output_pr: str = "'u', 'v', 'w'"

    # PALMPY paths and settings
    palmpy_module_path: str = ""
    palmpy_input_dir: str = ""
    palmpy_output_dir: str = ""
    palmpy_tmp_dir: str = ""
    palmpy_input_crs_epsg: int = 32648
    palmpy_mapdialect: str = "DM01AVZH24"
    palmpy_source_landuse_field: str = "OBJEKTART"
    palmpy_source_pavement_field: str = "BELAGSART"
    palmpy_origin_x: float = 0.0
    palmpy_origin_y: float = 0.0
    palmpy_dhm_file: str = ""
    palmpy_landuse_file: str = ""
    palmpy_tree_file: str = ""
    palmpy_pavement_file: str = ""
    palmpy_building_file: str = ""
    palmpy_simtime_seconds: int = 0
    palmpy_rotation_angle: float = 0.0
    palmpy_veg_height_bot: float = 1.0
    palmpy_set_vmag: int = 2
    palmpy_enable_terrain: bool = True
    palmpy_enable_landcover: bool = True
    palmpy_enable_buildings_2d: bool = True
    palmpy_enable_buildings_3d: bool = False
    palmpy_enable_pavement: bool = True
    palmpy_enable_canopy: bool = True

    # WRF4PALM
    wrf4palm_geostrophic: str = "p"
    soil_layer_thicknesses: str = "0.01, 0.02, 0.04, 0.06, 0.14, 0.26, 0.54, 1.86"
    soil_moisture_default: float = 0.3


class NamelistResult(BaseModel):
    project_slug: str
    namelist_wps: str
    namelist_input: str
    namelist_palmpy: str
    namelist_wrf4palm: str
    namelist_palm: str
    derived: dict
