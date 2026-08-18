"""基于真实 WPS／WRF namelist 文件的静态校验。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class NamelistParseError(ValueError):
    """无法解析 Fortran namelist 时抛出。"""


def parse_namelist_file(path: str | Path) -> dict[str, dict[str, Any]]:
    """使用 f90nml 读取真实 Fortran namelist 文件。"""
    file_path = Path(path)
    if not file_path.is_file():
        raise NamelistParseError(f"namelist 文件不存在: {file_path}")
    try:
        import f90nml
    except ImportError as exc:
        raise RuntimeError(
            "缺少 f90nml，无法可靠解析 Fortran namelist。请安装 requirements.txt。"
        ) from exc
    try:
        parsed = f90nml.read(str(file_path))
    except Exception as exc:
        raise NamelistParseError(f"Fortran namelist 语法或编码错误: {exc}") from exc
    return {
        str(group).lower(): _normalize(dict(values))
        for group, values in parsed.items()
    }


def validate_namelist_pair(
    wps_path: str | Path,
    wrf_path: str | Path,
    *,
    hard_constraints: dict[str, Any] | None = None,
    success_criteria: dict[str, Any] | None = None,
    environment_snapshot: dict[str, Any] | None = None,
    domain_requirement: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """校验已保存的一对 WPS／WRF 文件，不接受 LLM 重写的参数 JSON。"""
    wps = parse_namelist_file(wps_path)
    wrf = parse_namelist_file(wrf_path)
    hard = _dict_or_empty(hard_constraints)
    success = _dict_or_empty(success_criteria)
    snapshot = _dict_or_empty(environment_snapshot)
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    domain_geometry: dict[str, Any] | None = None

    def error(category: str, message: str) -> None:
        errors.append({"category": category, "message": message})

    def warning(category: str, message: str) -> None:
        warnings.append({"category": category, "message": message})

    _require_groups(wps, ("share", "geogrid", "ungrib", "metgrid"), "WPS", error)
    _require_groups(
        wrf,
        ("time_control", "domains", "physics", "dynamics", "bdy_control", "namelist_quilt"),
        "WRF",
        error,
    )
    if errors:
        return _result(wps, wrf, errors, warnings)

    share, geogrid = wps["share"], wps["geogrid"]
    time_control, domains, physics = wrf["time_control"], wrf["domains"], wrf["physics"]
    wps_max_dom = _positive_int(share.get("max_dom"))
    wrf_max_dom = _positive_int(domains.get("max_dom"))
    if wps_max_dom is None or wrf_max_dom is None:
        error("syntax", "WPS &share 和 WRF &domains 都必须提供正整数 max_dom。")
        return _result(wps, wrf, errors, warnings)
    if wps_max_dom != wrf_max_dom:
        error("cross_file", f"max_dom 不一致：WPS={wps_max_dom}，WRF={wrf_max_dom}。")
    max_dom = min(wps_max_dom, wrf_max_dom)

    _check_times(share, time_control, max_dom, error)
    _check_domains(geogrid, domains, max_dom, error, warning)
    _check_physics(physics, domains, max_dom, error, warning)
    _check_surface_physics_inputs(physics, domains, max_dom, error)
    _check_runtime_dependency_params(physics, error, warning)
    _check_fdda(
        _dict_or_empty(wrf.get("fdda")),
        time_control,
        max_dom,
        error,
        warning,
    )
    _check_environment(share, snapshot, error, warning)
    _check_requirements(domains, hard, success, max_dom, error)
    domain_geometry = _check_domain_requirement(
        geogrid,
        max_dom,
        domain_requirement,
        error,
        warning,
    )
    return _result(
        wps,
        wrf,
        errors,
        warnings,
        domain_geometry=domain_geometry,
    )


def validate_wps_namelist(
    wps_path: str | Path,
    *,
    environment_snapshot: dict[str, Any] | None = None,
    domain_requirement: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """校验可独立运行 WPS 的 namelist.wps，为 met_em 探测阶段提供门禁。"""
    wps = parse_namelist_file(wps_path)
    snapshot = _dict_or_empty(environment_snapshot)
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    domain_geometry: dict[str, Any] | None = None

    def error(category: str, message: str) -> None:
        errors.append({"category": category, "message": message})

    def warning(category: str, message: str) -> None:
        warnings.append({"category": category, "message": message})

    _require_groups(wps, ("share", "geogrid", "ungrib", "metgrid"), "WPS", error)
    if errors:
        return _wps_result(wps, errors, warnings)

    share, geogrid = wps["share"], wps["geogrid"]
    max_dom = _positive_int(share.get("max_dom"))
    if max_dom is None:
        error("syntax", "WPS &share 必须提供正整数 max_dom。")
        return _wps_result(wps, errors, warnings)

    for prefix in ("start", "end"):
        dates = [_date(item) for item in _values(share.get(f"{prefix}_date"))]
        if len(dates) != max_dom:
            error("syntax", f"WPS {prefix}_date 必须为全部 {max_dom} 个 domain 显式设置。")
    if _positive_int(share.get("interval_seconds")) is None:
        error("syntax", "WPS &share 必须提供有效 interval_seconds。")

    _check_wps_domains(geogrid, max_dom, error, warning)
    _check_environment(share, snapshot, error, warning)
    domain_geometry = _check_domain_requirement(
        geogrid,
        max_dom,
        domain_requirement,
        error,
        warning,
    )
    return _wps_result(
        wps,
        errors,
        warnings,
        domain_geometry=domain_geometry,
    )


def _check_domain_requirement(
    geogrid: dict[str, Any],
    max_dom: int,
    domain_requirement: dict[str, Any] | None,
    error,
    warning,
) -> dict[str, Any] | None:
    """把案例空间目标转换成 domain 几何硬门禁。"""
    if domain_requirement is None:
        if max_dom > 1:
            error(
                "domain_geometry",
                "多重嵌套配置缺少 SimulationCase.metadata.domain_requirement，"
                "无法验证目标 domain 的真实位置。",
            )
        return None
    try:
        from app.functions.domain_geometry import validate_domain_requirement

        report = validate_domain_requirement(
            geogrid,
            max_dom,
            domain_requirement,
        )
    except ValueError as exc:
        error("domain_geometry", f"无法执行 domain 空间校验：{exc}")
        return {"passed": False, "error": str(exc)}
    if report is None:
        return report
    if report.get("passed"):
        if report.get("tolerance_adjusted"):
            warning(
                "domain_geometry",
                (
                    f"{report['target_domain']} 中心偏移 "
                    f"{report['offset_km']:.1f} km，略高于默认 "
                    f"{report['default_tolerance_km']:.1f} km；"
                    "当前 i_parent_start/j_parent_start 已是确定性最优整数位置，"
                    f"按父域网格离散上限 {report['tolerance_km']:.1f} km 通过。"
                    "无需继续修改网格尺寸或嵌套起点。"
                ),
            )
        return report

    target_domain = report["target_domain"]
    if report["mode"] == "center":
        actual = report["actual_center"]
        target = report["target"]
        error(
            "domain_geometry",
            (
                f"{target_domain} 实际中心为 "
                f"{actual['latitude']:.5f}N, {actual['longitude']:.5f}E，"
                f"目标中心为 {target['latitude']:.5f}N, {target['longitude']:.5f}E，"
                f"偏移 {report['offset_km']:.1f} km，"
                f"超过容差 {report['tolerance_km']:.1f} km。"
                f"当前 i_parent_start={report['actual_i_parent_start']}、"
                f"j_parent_start={report['actual_j_parent_start']}；"
                f"共享目标中心时建议分别为 {report['suggested_i_parent_start']} 和 "
                f"{report['suggested_j_parent_start']}。"
            ),
        )
    else:
        error(
            "domain_geometry",
            (
                f"目标点不满足 {target_domain} 覆盖要求："
                f"inside={report['target_inside_domain']}，"
                f"距最近边界 {report['edge_buffer_km']:.1f} km，"
                f"要求至少 {report['min_edge_buffer_km']:.1f} km。"
            ),
        )
    return report


def _require_groups(namelist: dict, groups: tuple[str, ...], label: str, error) -> None:
    for group in groups:
        if group not in namelist:
            error("syntax", f"{label} 缺少必需 namelist 分组 &{group}。")


def _check_times(share: dict, time_control: dict, max_dom: int, error) -> None:
    wps_interval = _positive_int(share.get("interval_seconds"))
    wrf_interval = _positive_int(time_control.get("interval_seconds"))
    if wps_interval is None or wrf_interval is None:
        error("syntax", "WPS 与 WRF 都必须提供有效 interval_seconds。")
    elif wps_interval != wrf_interval:
        error("cross_file", f"interval_seconds 不一致：WPS={wps_interval}，WRF={wrf_interval}。")

    for prefix in ("start", "end"):
        wps_dates = [_date(item) for item in _values(share.get(f"{prefix}_date"))]
        wrf_dates = _wrf_dates(time_control, prefix, max_dom)
        if len(wps_dates) != max_dom or wrf_dates is None:
            error("syntax", f"{prefix} 时间必须为全部 {max_dom} 个 domain 显式设置。")
        elif wps_dates != wrf_dates:
            error("cross_file", f"{prefix} 时间在 WPS 与 WRF 中不一致。")


def _check_domains(geogrid: dict, domains: dict, max_dom: int, error, warning) -> None:
    fields = ("parent_grid_ratio", "i_parent_start", "j_parent_start", "e_we", "e_sn")
    for field in fields:
        left, right = _values(geogrid.get(field)), _values(domains.get(field))
        if len(left) != max_dom or len(right) != max_dom:
            error("syntax", f"{field} 必须在 WPS 与 WRF 中各包含 {max_dom} 个值。")
        elif left != right:
            error("cross_file", f"{field} 在 WPS 与 WRF 中不一致。")

    _check_parent_ids(geogrid, domains, max_dom, error)

    ratios = _numbers(geogrid.get("parent_grid_ratio"), max_dom)
    e_we = _numbers(geogrid.get("e_we"), max_dom)
    e_sn = _numbers(geogrid.get("e_sn"), max_dom)
    i_start = _numbers(geogrid.get("i_parent_start"), max_dom)
    j_start = _numbers(geogrid.get("j_parent_start"), max_dom)
    if any(values is None for values in (ratios, e_we, e_sn, i_start, j_start)):
        return
    if ratios[0] != 1 or i_start[0] != 1 or j_start[0] != 1:
        error("domain", "d01 的 parent_grid_ratio、i_parent_start、j_parent_start 必须均为 1。")
    for index in range(1, max_dom):
        ratio = ratios[index]
        if ratio <= 1:
            error("domain", f"d{index + 1:02d} 的 parent_grid_ratio 必须大于 1。")
            continue
        if ratio % 2 == 0:
            warning("domain", f"d{index + 1:02d} 使用偶数嵌套比 {ratio}，需要验证依据。")
        if (e_we[index] - 1) % ratio or (e_sn[index] - 1) % ratio:
            error("domain", f"d{index + 1:02d} 网格数与嵌套比不对齐。")
        i_end = i_start[index] + (e_we[index] - 1) // ratio
        j_end = j_start[index] + (e_sn[index] - 1) // ratio
        if i_end > e_we[index - 1] or j_end > e_sn[index - 1]:
            error("domain", f"d{index + 1:02d} 超出父域边界。")
        elif i_start[index] < 5 or j_start[index] < 5 or i_end > e_we[index - 1] - 4 or j_end > e_sn[index - 1] - 4:
            error("domain", f"d{index + 1:02d} 距父域边界不足推荐缓冲。")

    _check_domain_scale_sanity(geogrid, max_dom, error, warning)

    for field in ("dx", "dy"):
        left, right = _first_number(geogrid.get(field)), _first_number(domains.get(field))
        if left is None or right is None:
            error("syntax", f"WPS 与 WRF 都必须提供 d01 {field}。")
        elif left != right:
            error("cross_file", f"d01 {field} 不一致：WPS={left:g}，WRF={right:g}。")
    time_step, dx = _first_number(domains.get("time_step")), _first_number(domains.get("dx"))
    if time_step is None:
        error("syntax", "WRF &domains 缺少 time_step。")
    elif dx is not None and time_step > 6 * dx / 1000:
        error("domain", f"time_step={time_step:g}s 超过 d01 的经验上限。")
    elif dx is not None and time_step > 4 * dx / 1000:
        warning("domain", f"time_step={time_step:g}s 偏大，复杂地形建议进一步降低。")


def _check_wps_domains(geogrid: dict, max_dom: int, error, warning) -> None:
    """校验 WPS 单文件阶段所需的嵌套参数。"""
    fields = ("parent_id", "parent_grid_ratio", "i_parent_start", "j_parent_start", "e_we", "e_sn")
    for field in fields:
        if len(_values(geogrid.get(field))) != max_dom:
            error("syntax", f"WPS {field} 必须包含 {max_dom} 个值。")
    _check_parent_ids(geogrid, None, max_dom, error)

    ratios = _numbers(geogrid.get("parent_grid_ratio"), max_dom)
    e_we = _numbers(geogrid.get("e_we"), max_dom)
    e_sn = _numbers(geogrid.get("e_sn"), max_dom)
    i_start = _numbers(geogrid.get("i_parent_start"), max_dom)
    j_start = _numbers(geogrid.get("j_parent_start"), max_dom)
    if any(values is None for values in (ratios, e_we, e_sn, i_start, j_start)):
        return
    if ratios[0] != 1 or i_start[0] != 1 or j_start[0] != 1:
        error("domain", "d01 的 parent_grid_ratio、i_parent_start、j_parent_start 必须均为 1。")
    for index in range(1, max_dom):
        ratio = ratios[index]
        if ratio <= 1:
            error("domain", f"d{index + 1:02d} 的 parent_grid_ratio 必须大于 1。")
            continue
        if ratio % 2 == 0:
            warning("domain", f"d{index + 1:02d} 使用偶数嵌套比 {ratio}，需要验证依据。")
        if (e_we[index] - 1) % ratio or (e_sn[index] - 1) % ratio:
            error("domain", f"d{index + 1:02d} 网格数与嵌套比不对齐。")
        i_end = i_start[index] + (e_we[index] - 1) // ratio
        j_end = j_start[index] + (e_sn[index] - 1) // ratio
        if i_end > e_we[index - 1] or j_end > e_sn[index - 1]:
            error("domain", f"d{index + 1:02d} 超出父域边界。")
        elif (
            i_start[index] < 5
            or j_start[index] < 5
            or i_end > e_we[index - 1] - 4
            or j_end > e_sn[index - 1] - 4
        ):
            error("domain", f"d{index + 1:02d} 距父域边界不足推荐缓冲。")

    _check_domain_scale_sanity(geogrid, max_dom, error, warning)


def _check_domain_scale_sanity(geogrid: dict, max_dom: int, error, warning) -> None:
    """拒绝明显不符合区域嵌套模拟常识的 domain 尺度。"""
    ratios = _numbers(geogrid.get("parent_grid_ratio"), max_dom)
    e_we = _numbers(geogrid.get("e_we"), max_dom)
    e_sn = _numbers(geogrid.get("e_sn"), max_dom)
    i_start = _numbers(geogrid.get("i_parent_start"), max_dom)
    j_start = _numbers(geogrid.get("j_parent_start"), max_dom)
    dx = _first_number(geogrid.get("dx"))
    dy = _first_number(geogrid.get("dy"))
    if any(values is None for values in (ratios, e_we, e_sn, i_start, j_start)):
        return
    if dx is None or dy is None:
        return

    d01_width_km = (e_we[0] - 1) * dx / 1000.0
    d01_height_km = (e_sn[0] - 1) * dy / 1000.0
    if max_dom > 1 and (d01_width_km > 6000 or d01_height_km > 6000):
        error(
            "domain",
            (
                "d01 水平跨度过大："
                f"{d01_width_km:.0f} km × {d01_height_km:.0f} km。"
                "区域嵌套模拟不能把最内层网格数逐层乘回外层；"
                "请独立设计每层覆盖范围和嵌套位置。"
            ),
        )

    for index in range(1, max_dom):
        ratio = ratios[index]
        if ratio <= 1:
            continue
        child_width_in_parent = (e_we[index] - 1) / ratio
        child_height_in_parent = (e_sn[index] - 1) / ratio
        parent_width = max(e_we[index - 1] - 1, 1)
        parent_height = max(e_sn[index - 1] - 1, 1)
        if child_width_in_parent / parent_width > 0.85:
            warning("domain", f"d{index + 1:02d} 横向几乎占满父域，边界缓冲可能不足。")
        if child_height_in_parent / parent_height > 0.85:
            warning("domain", f"d{index + 1:02d} 纵向几乎占满父域，边界缓冲可能不足。")


def _check_parent_ids(
    geogrid: dict,
    domains: dict | None,
    max_dom: int,
    error,
) -> None:
    """校验 WPS／WRF 的 parent_id 约定，允许 WRF d01 使用 0。"""
    wps_parent_ids = _numbers(geogrid.get("parent_id"), max_dom)
    if wps_parent_ids is None:
        return
    if wps_parent_ids[0] != 1:
        error("domain", "WPS d01 的 parent_id 必须为 1。")
    for index, parent_id in enumerate(wps_parent_ids[1:], start=2):
        if parent_id < 1 or parent_id >= index:
            error("domain", f"WPS d{index:02d} 的 parent_id 必须指向已有父域。")

    if domains is None:
        return
    wrf_parent_ids = _numbers(domains.get("parent_id"), max_dom)
    if wrf_parent_ids is None:
        return
    if wrf_parent_ids[0] not in {0, 1}:
        error("domain", "WRF d01 的 parent_id 只能为 0 或 1。")
        return
    normalized_wrf = [1, *wrf_parent_ids[1:]]
    if normalized_wrf != wps_parent_ids:
        error("cross_file", "parent_id 的嵌套关系在 WPS 与 WRF 中不一致。")


def _check_physics(physics: dict, domains: dict, max_dom: int, error, warning) -> None:
    pbl = _numbers(physics.get("bl_pbl_physics"), max_dom)
    sfclay = _numbers(physics.get("sf_sfclay_physics"), max_dom)
    pairs = {1: {1, 91}, 2: {2}, 5: {1, 2, 5, 91}, 6: {1, 2, 5, 91}, 7: {1, 7, 91}, 8: {1, 2, 91}, 9: {1, 2, 91}, 10: {10}, 11: {1, 91}, 12: {1, 91}, 99: {1, 91}}
    if pbl is not None and sfclay is not None:
        for index, (pbl_id, sfclay_id) in enumerate(zip(pbl, sfclay), start=1):
            if pbl_id in pairs and sfclay_id not in pairs[pbl_id]:
                error("physics", f"d{index:02d} 的 PBL 与近地面层方案不兼容。")
    cu, dx = _numbers(physics.get("cu_physics"), max_dom), _numbers(domains.get("dx"), max_dom)
    if cu is not None and dx is not None:
        for index, (cu_id, dx_value) in enumerate(zip(cu, dx), start=1):
            if cu_id and dx_value < 4000:
                warning("physics", f"d{index:02d} 网格距小于 4 km 但仍启用积云方案。")


def _check_surface_physics_inputs(
    physics: dict,
    domains: dict,
    max_dom: int,
    error,
) -> None:
    """校验陆面方案与土壤层、fractional sea ice 的确定性依赖。"""
    surface_schemes = _numbers(physics.get("sf_surface_physics"), max_dom)
    if surface_schemes is None:
        return

    soil_levels = _first_number(domains.get("num_metgrid_soil_levels"))
    if soil_levels is not None and soil_levels <= 0:
        dependent_domains = [
            f"d{index:02d}"
            for index, scheme in enumerate(surface_schemes, start=1)
            if scheme not in {0, 1}
        ]
        if dependent_domains:
            error(
                "physics",
                "以下 domain 使用需要土壤层输入的陆面方案，但 "
                f"num_metgrid_soil_levels={soil_levels:g}："
                + ", ".join(dependent_domains),
            )

    fractional_seaice = _numbers(physics.get("fractional_seaice"), max_dom)
    if fractional_seaice is None:
        return
    incompatible_domains = [
        f"d{index:02d}"
        for index, (enabled, scheme) in enumerate(
            zip(fractional_seaice, surface_schemes),
            start=1,
        )
        if enabled and scheme != 2
    ]
    if incompatible_domains:
        error(
            "physics",
            "fractional_seaice=1 仅与 Noah LSM（sf_surface_physics=2）"
            "组合使用；不兼容 domain："
            + ", ".join(incompatible_domains),
        )


def _check_runtime_dependency_params(physics: dict, error, warning) -> None:
    """Check namelist switches that imply files must exist at WRF runtime."""
    ghg_input = _first_number(physics.get("ghg_input"))
    if ghg_input is None:
        warning(
            "runtime_dependency",
            "未显式设置 ghg_input；WRF 4.4+ 可能默认读取 CAMtr_volume_mixing_ratio。普通短时天气模拟建议设置 ghg_input=0。",
        )
    elif int(ghg_input) == 1:
        warning(
            "runtime_dependency",
            "ghg_input=1 会要求运行目录存在精确文件名 CAMtr_volume_mixing_ratio；run_wrf 会在执行前检查该依赖。",
        )

    unsupported_cam_params = [
        name for name in ("cam_abs_dim1", "cam_abs_dim2") if name in physics
    ]
    if unsupported_cam_params:
        error(
            "unsupported_parameter",
            "不要把 CLWRF/CAMtr 文件缺失问题修成无依据的 CAM namelist 参数："
            + ", ".join(unsupported_cam_params),
        )


def _check_fdda(
    fdda: dict,
    time_control: dict,
    max_dom: int,
    error,
    warning,
) -> None:
    """校验观测 nudging 的参数维度、单位和确定性依赖关系。"""
    raw_enabled = _values(fdda.get("obs_nudge_opt"))
    if not raw_enabled:
        return

    enabled = _binary_numbers(raw_enabled, max_dom)
    if enabled is None:
        error(
            "fdda",
            f"obs_nudge_opt 必须显式提供 {max_dom} 个 0/1 逐 domain 值。",
        )
        return
    if not any(enabled):
        return

    required_per_domain = (
        "fdda_start",
        "fdda_end",
        "obs_nudge_wind",
        "obs_nudge_temp",
        "obs_nudge_mois",
        "obs_rinxy",
        "obs_twindo",
        "obs_ionf",
    )
    parsed: dict[str, list[float]] = {}
    for name in required_per_domain:
        if name.startswith("obs_nudge_"):
            values = _binary_numbers(fdda.get(name), max_dom)
        else:
            values = _float_numbers(fdda.get(name), max_dom)
        if values is None:
            value_kind = "0/1 逐 domain 值" if name.startswith("obs_nudge_") else "逐 domain 值"
            error(
                "fdda",
                f"启用 obs nudging 时，{name} 必须显式提供 {max_dom} 个{value_kind}。",
            )
        else:
            parsed[name] = values

    single_entry_names = (
        "max_obs",
        "obs_rinsig",
        "obs_npfi",
        "obs_idynin",
        "obs_dtramp",
        "obs_prt_max",
        "obs_ipf_in4dob",
        "obs_ipf_errob",
        "obs_ipf_nudob",
        "obs_ipf_init",
    )
    for name in single_entry_names:
        if name in fdda and len(_values(fdda.get(name))) != 1:
            error("fdda", f"{name} 是单值参数，不能按 max_dom 展开。")

    wind = parsed.get("obs_nudge_wind")
    temp = parsed.get("obs_nudge_temp")
    moisture = parsed.get("obs_nudge_mois")
    variable_controls = (
        ("wind", wind, "obs_coef_wind"),
        ("temp", temp, "obs_coef_temp"),
        ("mois", moisture, "obs_coef_mois"),
    )
    coefficients: dict[str, list[float]] = {}
    for variable, switches, coefficient_name in variable_controls:
        if switches is None or not any(switches):
            continue
        values = _float_numbers(fdda.get(coefficient_name), max_dom)
        if values is None:
            error(
                "fdda",
                f"启用 obs_nudge_{variable} 时，{coefficient_name} 必须显式提供 "
                f"{max_dom} 个逐 domain 值。",
            )
        else:
            coefficients[coefficient_name] = values

    if not any(any(values or []) for values in (wind, temp, moisture)):
        error("fdda", "已启用 obs nudging，但风、温度和水汽 nudging 均未启用。")

    max_obs = _single_float(fdda.get("max_obs"))
    if max_obs is None or max_obs <= 0:
        error("fdda", "启用 obs nudging 时，max_obs 必须是正的单值参数。")
    elif max_obs < 1000:
        warning(
            "fdda",
            f"max_obs={max_obs:g} 较小；适用观测数超过该值时 WRF 会停止，请依据实际观测量确认。",
        )

    obs_idynin = _single_float(fdda.get("obs_idynin"), default=0.0)
    obs_dtramp = _single_float(fdda.get("obs_dtramp"), default=0.0)
    if obs_idynin not in (0.0, 1.0):
        error("fdda", "obs_idynin 必须是单值 0 或 1。")
    if obs_dtramp is None:
        error("fdda", "obs_dtramp 必须是单值分钟数。")
    elif obs_dtramp != 0 and obs_idynin != 1.0:
        error("fdda", "obs_dtramp 非零时必须设置单值 obs_idynin=1。")

    interval_name = ""
    interval_values: list[float] | None = None
    has_interval = "auxinput11_interval" in time_control
    has_interval_seconds = "auxinput11_interval_s" in time_control
    if has_interval and has_interval_seconds:
        error(
            "fdda",
            "auxinput11_interval 与 auxinput11_interval_s 不能同时设置；请选择与单位一致的一种。",
        )
    elif has_interval_seconds:
        interval_name = "auxinput11_interval_s"
        interval_values = _integer_numbers(time_control.get(interval_name), max_dom)
    elif has_interval:
        interval_name = "auxinput11_interval"
        interval_values = _integer_numbers(time_control.get(interval_name), max_dom)
    else:
        error(
            "fdda",
            "启用 obs nudging 时必须设置 auxinput11_interval 或 auxinput11_interval_s。",
        )

    if interval_name:
        if interval_values is None:
            error(
                "fdda",
                f"{interval_name} 必须显式提供 {max_dom} 个逐 domain 整数值；"
                "不能写成 240.0 这类浮点字面量。",
            )
        elif any(value <= 0 for value in interval_values):
            error("fdda", f"{interval_name} 的所有值都必须大于 0。")
        elif interval_name == "auxinput11_interval" and any(
            value >= 1000 for value in interval_values
        ):
            error(
                "fdda",
                "auxinput11_interval 出现四位数值，疑似把秒数写入了无 _s 后缀的参数；"
                "若值表示秒，请使用 auxinput11_interval_s。",
            )

    auxinput11_end_h = _integer_numbers(
        time_control.get("auxinput11_end_h"),
        max_dom,
    )
    if auxinput11_end_h is None:
        error(
            "fdda",
            f"auxinput11_end_h 必须显式提供 {max_dom} 个逐 domain 整数小时值；"
            "例如 3 小时必须写成 3，不能写成 3.0。",
        )

    run_minutes = _run_duration_minutes(time_control)
    run_hours = run_minutes / 60.0 if run_minutes and run_minutes > 0 else None

    for index, is_enabled in enumerate(enabled):
        if not is_enabled:
            continue
        domain = f"d{index + 1:02d}"
        for variable, switches, coefficient_name in variable_controls:
            coefficient = coefficients.get(coefficient_name)
            if (
                switches is not None
                and switches[index] > 0
                and coefficient is not None
                and coefficient[index] <= 0
            ):
                error("fdda", f"{domain} 的 {coefficient_name} 必须大于 0。")

        radius = parsed.get("obs_rinxy")
        if radius is not None and radius[index] <= 0:
            error("fdda", f"{domain} 的 obs_rinxy 必须大于 0 km。")

        frequency = parsed.get("obs_ionf")
        if frequency is not None and frequency[index] <= 0:
            error("fdda", f"{domain} 的 obs_ionf 必须是正数。")

        start = parsed.get("fdda_start")
        end = parsed.get("fdda_end")
        if start is not None and end is not None:
            start_minutes = start[index]
            end_minutes = end[index]
            if start_minutes < 0:
                error("fdda", f"{domain} 的 fdda_start 不能小于 0 分钟。")
            if end_minutes <= start_minutes:
                error("fdda", f"{domain} 的 fdda_end 必须晚于 fdda_start。")
            if (
                run_hours is not None
                and run_minutes is not None
                and run_minutes >= 60
                and abs(end_minutes - run_hours) < 1e-6
            ):
                error(
                    "fdda",
                    f"{domain} 的 fdda_end={end_minutes:g} 疑似误用了小时；"
                    f"该模拟总时长为 {run_minutes:g} 分钟。",
                )
            if (
                run_minutes is not None
                and end_minutes < run_minutes
                and obs_idynin != 1.0
            ):
                error(
                    "fdda",
                    f"{domain} 的同化在模拟结束前停止，必须设置单值 obs_idynin=1 "
                    "并明确退坡方案。",
                )
            if (
                obs_dtramp is not None
                and abs(obs_dtramp) > end_minutes - start_minutes
            ):
                error(
                    "fdda",
                    f"{domain} 的 abs(obs_dtramp) 不能超过同化时段长度。",
                )
            if start_minutes > 0:
                warning(
                    "fdda",
                    f"{domain} 使用非零 fdda_start；官方详细指南提示该参数在部分实现中"
                    "可能不起作用，必须通过目标构建日志验证。",
                )
            if (
                auxinput11_end_h is not None
                and end_minutes >= 60
                and abs(auxinput11_end_h[index] - end_minutes) < 1e-6
            ):
                error(
                    "fdda",
                    f"{domain} 的 auxinput11_end_h 与 fdda_end 使用了相同数值，"
                    "但前者单位是小时、后者单位是分钟。",
                )

        if auxinput11_end_h is not None and auxinput11_end_h[index] <= 0:
            error("fdda", f"{domain} 的 auxinput11_end_h 必须大于 0 小时。")

        windows = parsed.get("obs_twindo")
        if windows is None:
            continue
        half_window_hours = windows[index]
        if half_window_hours <= 0:
            error("fdda", f"{domain} 的 obs_twindo 必须大于 0 小时。")
        elif half_window_hours >= 24:
            error(
                "fdda",
                f"{domain} 的 obs_twindo={half_window_hours:g} 小时，疑似把分钟值直接写入小时参数；"
                "例如 30 分钟必须写为 0.5。",
            )
        elif half_window_hours > 6:
            warning(
                "fdda",
                f"{domain} 的 obs_twindo={half_window_hours:g} 小时明显偏大，请依据观测频率确认。",
            )


def _check_environment(share: dict, snapshot: dict, error, warning) -> None:
    if not snapshot:
        warning("environment", "未找到远程环境快照，无法核对软件版本和强迫数据事实。")
        return
    era5_data = _dict_or_empty(snapshot.get("era5_data"))
    software = _dict_or_empty(snapshot.get("software"))
    detected = _positive_int(era5_data.get("detected_interval_seconds"))
    configured = _positive_int(share.get("interval_seconds"))
    if detected and configured and detected != configured:
        error("data", f"强迫数据间隔为 {detected}s，但 interval_seconds={configured}s。")
    if software.get("wrf_version") in ("", "unknown", None):
        warning("environment", "未检测到 WRF 版本，版本相关参数仍需后续确认。")


def _check_requirements(domains: dict, hard: dict, success: dict, max_dom: int, error) -> None:
    expected_dom = hard.get("max_dom") or hard.get("domain_count")
    if expected_dom is not None and _positive_int(expected_dom) != max_dom:
        error("requirements", f"用户要求 {expected_dom} 个 domain，配置为 {max_dom} 个。")
    expected_dx = hard.get("finest_resolution_m") or hard.get("target_resolution_m") or success.get("finest_resolution_m")
    dx = _numbers(domains.get("dx"), max_dom)
    if expected_dx is not None and dx is not None and min(dx) != _first_number(expected_dx):
        error("requirements", f"最细网格距未满足用户要求 {expected_dx}m。")


def _wrf_dates(group: dict, prefix: str, max_dom: int) -> list[str] | None:
    fields = ("year", "month", "day", "hour", "minute", "second")
    columns = []
    for field in fields:
        raw_value = group.get(f"{prefix}_{field}")
        if raw_value is None and field in {"minute", "second"}:
            raw_value = [0] * max_dom
        columns.append(_numbers(raw_value, max_dom))
    if any(column is None for column in columns):
        return None
    return [
        f"{columns[0][index]:04d}-{columns[1][index]:02d}-{columns[2][index]:02d}_{columns[3][index]:02d}:{columns[4][index]:02d}:{columns[5][index]:02d}"
        for index in range(max_dom)
    ]


def _normalize(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key).lower(): _normalize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    return value


def _dict_or_empty(value: Any) -> dict[str, Any]:
    """把可选元数据安全收敛为 dict，列表型自然语言约束不参与结构化校验。"""
    return value if isinstance(value, dict) else {}


def _values(value: Any) -> list[Any]:
    return value if isinstance(value, list) else ([] if value is None else [value])


def _numbers(value: Any, count: int) -> list[int] | None:
    values = _values(value)
    if len(values) != count:
        return None
    try:
        return [int(float(item)) for item in values]
    except (TypeError, ValueError):
        return None


def _float_numbers(value: Any, count: int) -> list[float] | None:
    """返回长度严格等于 count 的浮点数组。"""
    values = _values(value)
    if len(values) != count:
        return None
    try:
        return [float(item) for item in values]
    except (TypeError, ValueError):
        return None


def _integer_numbers(value: Any, count: int) -> list[int] | None:
    """返回长度严格等于 count、且字面类型确为整数的数组。"""
    values = _values(value)
    if len(values) != count:
        return None
    if any(isinstance(item, bool) or not isinstance(item, int) for item in values):
        return None
    return values


def _binary_numbers(value: Any, count: int) -> list[float] | None:
    """返回长度严格等于 count 的 0/1 数组。"""
    values = _float_numbers(value, count)
    if values is None or any(item not in (0.0, 1.0) for item in values):
        return None
    return values


def _single_float(value: Any, *, default: float | None = None) -> float | None:
    """读取一个标量；缺失时可返回指定默认值，数组形式一律拒绝。"""
    if value is None:
        return default
    values = _values(value)
    if len(values) != 1:
        return None
    try:
        return float(values[0])
    except (TypeError, ValueError):
        return None


def _run_duration_minutes(time_control: dict[str, Any]) -> float | None:
    """从 WRF run_* 参数计算模拟总时长（分钟）。"""
    fields = (
        ("run_days", 1440.0),
        ("run_hours", 60.0),
        ("run_minutes", 1.0),
        ("run_seconds", 1.0 / 60.0),
    )
    total = 0.0
    found = False
    for name, multiplier in fields:
        if name not in time_control:
            continue
        number = _single_float(time_control.get(name))
        if number is None or number < 0:
            return None
        total += number * multiplier
        found = True
    return total if found and total > 0 else None


def _first_number(value: Any) -> float | None:
    values = _values(value)
    try:
        return float(values[0])
    except (IndexError, TypeError, ValueError):
        return None


def _positive_int(value: Any) -> int | None:
    number = _first_number(value)
    return int(number) if number is not None and number > 0 else None


def _date(value: Any) -> str:
    return str(value).strip().replace(" ", "_")


def _result(
    wps: dict,
    wrf: dict,
    errors: list[dict],
    warnings: list[dict],
    *,
    domain_geometry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "parsed_groups": {"wps": sorted(wps), "wrf": sorted(wrf)},
    }
    if domain_geometry is not None:
        result["domain_geometry"] = domain_geometry
    return result


def _wps_result(
    wps: dict,
    errors: list[dict],
    warnings: list[dict],
    *,
    domain_geometry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the result shape for an independent WPS validation."""
    result = {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "wps": wps,
    }
    if domain_geometry is not None:
        result["domain_geometry"] = domain_geometry
    return result
