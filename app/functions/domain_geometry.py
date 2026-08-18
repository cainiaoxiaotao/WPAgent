"""WRF 域几何计算 — LCC 投影正反算和嵌套位置自动确定。

参考 WRFDomainWizard 的实现逻辑（wrf.projection.js + geogrid.js）：
1. 用 pyproj 配出 WRF 兼容的 LCC 投影（球体地球, a=6370000m）
2. 网格原点偏移 = ref_lat/lon 的投影坐标 - 网格范围的一半
3. lat/lon → (i,j)：投影坐标减去偏移后除以 dx/dy
"""

from __future__ import annotations

from math import asin, cos, radians, sin, sqrt
from typing import Any

from pyproj import Proj

EARTH_RADIUS = 6370000  # WRF 使用的球体地球半径 (m)


def _read_latitude_longitude(requirement: dict[str, Any]) -> tuple[float, float]:
    """读取目标经纬度，兼容旧的 center 写法并统一转为数值。"""
    latitude = requirement.get("latitude", requirement.get("lat"))
    longitude = requirement.get(
        "longitude",
        requirement.get("lon", requirement.get("lng")),
    )

    if latitude is None or longitude is None:
        center = requirement.get("center")
        if isinstance(center, dict):
            latitude = center.get("latitude", center.get("lat"))
            longitude = center.get(
                "longitude",
                center.get("lon", center.get("lng")),
            )
        elif isinstance(center, (list, tuple)) and len(center) >= 2:
            latitude, longitude = center[0], center[1]

    try:
        return float(latitude), float(longitude)
    except (TypeError, ValueError) as exc:
        raise ValueError("domain_requirement 必须提供数值 latitude 和 longitude。") from exc


def normalize_domain_requirement(
    requirement: dict[str, Any] | None,
    *,
    max_dom: int | None = None,
) -> dict[str, Any] | None:
    """校验并标准化 SimulationCase 中的结构化 domain 空间要求。"""
    if requirement is None:
        return None
    if not isinstance(requirement, dict):
        raise ValueError("domain_requirement 必须是 JSON 对象。")

    mode = str(requirement.get("mode") or "center").strip().lower()
    if mode not in {"center", "coverage"}:
        raise ValueError("domain_requirement.mode 只能是 center 或 coverage。")

    raw_domain = requirement.get("target_domain", max_dom)
    if isinstance(raw_domain, str):
        raw_domain = raw_domain.strip().lower()
        if raw_domain.startswith("d"):
            raw_domain = raw_domain[1:]
    try:
        target_domain = int(raw_domain)
    except (TypeError, ValueError) as exc:
        raise ValueError("domain_requirement.target_domain 必须是 d04 或 4 这类 domain 编号。") from exc
    if target_domain < 1:
        raise ValueError("domain_requirement.target_domain 必须大于或等于 1。")
    if max_dom is not None and target_domain > max_dom:
        raise ValueError(
            f"domain_requirement.target_domain={target_domain} 不在 1..{max_dom} 范围内。"
        )

    latitude, longitude = _read_latitude_longitude(requirement)
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("domain_requirement 的经纬度超出有效范围。")

    normalized: dict[str, Any] = {
        "target_domain": target_domain,
        "mode": mode,
        "latitude": latitude,
        "longitude": longitude,
    }
    optional_fields = {
        "tolerance_km": 0.0,
        "min_edge_buffer_km": 0.0,
    }
    for field, minimum in optional_fields.items():
        if field not in requirement:
            continue
        try:
            value = float(requirement[field])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"domain_requirement.{field} 必须是数值。") from exc
        if value < minimum:
            raise ValueError(f"domain_requirement.{field} 不能小于 {minimum:g}。")
        normalized[field] = value
    return normalized


def haversine_distance_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """计算两个经纬度点之间的球面距离。"""
    lat_a, lat_b = radians(latitude_a), radians(latitude_b)
    delta_lat = lat_b - lat_a
    delta_lon = radians(longitude_b - longitude_a)
    value = (
        sin(delta_lat / 2.0) ** 2
        + cos(lat_a) * cos(lat_b) * sin(delta_lon / 2.0) ** 2
    )
    return 2.0 * (EARTH_RADIUS / 1000.0) * asin(min(1.0, sqrt(value)))


def _number_list(value: Any, count: int, field: str) -> list[float]:
    """把 namelist 单值或数组转换为指定长度的浮点数组。"""
    values = value if isinstance(value, list) else [value]
    if len(values) != count:
        raise ValueError(f"{field} 必须包含 {count} 个值。")
    try:
        return [float(item) for item in values]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} 必须全部是数值。") from exc


def _single_number(value: Any, field: str) -> float:
    """读取 namelist 中应为单值的数值参数。"""
    values = value if isinstance(value, list) else [value]
    try:
        return float(values[0])
    except (IndexError, TypeError, ValueError) as exc:
        raise ValueError(f"{field} 必须提供数值。") from exc


def calculate_domain_geometries(
    geogrid: dict[str, Any],
    max_dom: int,
) -> list[dict[str, Any]]:
    """根据 WPS 嵌套参数计算每个 domain 的实际投影范围和中心经纬度。"""
    map_proj = str(geogrid.get("map_proj") or "").strip().lower()
    if map_proj not in {"lambert", "lambert_conformal", "lcc"}:
        raise ValueError(
            "当前确定性空间校验仅支持 Lambert 投影；"
            f"本次 map_proj={map_proj or 'missing'}。"
        )

    parent_ids = [int(item) for item in _number_list(geogrid.get("parent_id"), max_dom, "parent_id")]
    ratios = [int(item) for item in _number_list(
        geogrid.get("parent_grid_ratio"), max_dom, "parent_grid_ratio"
    )]
    i_starts = [int(item) for item in _number_list(
        geogrid.get("i_parent_start"), max_dom, "i_parent_start"
    )]
    j_starts = [int(item) for item in _number_list(
        geogrid.get("j_parent_start"), max_dom, "j_parent_start"
    )]
    e_we = [int(item) for item in _number_list(geogrid.get("e_we"), max_dom, "e_we")]
    e_sn = [int(item) for item in _number_list(geogrid.get("e_sn"), max_dom, "e_sn")]
    dx = _single_number(geogrid.get("dx"), "dx")
    dy = _single_number(geogrid.get("dy"), "dy")
    ref_lat = _single_number(geogrid.get("ref_lat"), "ref_lat")
    ref_lon = _single_number(geogrid.get("ref_lon"), "ref_lon")
    truelat1 = _single_number(geogrid.get("truelat1"), "truelat1")
    truelat2 = _single_number(geogrid.get("truelat2", truelat1), "truelat2")
    stand_lon = _single_number(geogrid.get("stand_lon", ref_lon), "stand_lon")
    proj = make_lcc_projection(ref_lat, ref_lon, truelat1, truelat2, stand_lon)
    ref_x, ref_y = proj(ref_lon, ref_lat)

    geometries: list[dict[str, Any]] = []
    for index in range(max_dom):
        if index == 0:
            domain_dx, domain_dy = dx, dy
            sw_x = ref_x - (e_we[index] - 1) * domain_dx / 2.0
            sw_y = ref_y - (e_sn[index] - 1) * domain_dy / 2.0
        else:
            parent_index = parent_ids[index] - 1
            if parent_index < 0 or parent_index >= index:
                raise ValueError(f"d{index + 1:02d} 的 parent_id 无效。")
            ratio = ratios[index]
            if ratio <= 1:
                raise ValueError(f"d{index + 1:02d} 的 parent_grid_ratio 必须大于 1。")
            parent = geometries[parent_index]
            domain_dx = parent["dx_m"] / ratio
            domain_dy = parent["dy_m"] / ratio
            sw_x = parent["sw_x_m"] + (i_starts[index] - 1) * parent["dx_m"]
            sw_y = parent["sw_y_m"] + (j_starts[index] - 1) * parent["dy_m"]

        ne_x = sw_x + (e_we[index] - 1) * domain_dx
        ne_y = sw_y + (e_sn[index] - 1) * domain_dy
        center_x = (sw_x + ne_x) / 2.0
        center_y = (sw_y + ne_y) / 2.0
        center_lon, center_lat = proj(center_x, center_y, inverse=True)
        sw_lon, sw_lat = proj(sw_x, sw_y, inverse=True)
        ne_lon, ne_lat = proj(ne_x, ne_y, inverse=True)
        geometries.append({
            "domain": index + 1,
            "parent_id": parent_ids[index],
            "dx_m": domain_dx,
            "dy_m": domain_dy,
            "sw_x_m": sw_x,
            "sw_y_m": sw_y,
            "ne_x_m": ne_x,
            "ne_y_m": ne_y,
            "center_latitude": center_lat,
            "center_longitude": center_lon,
            "southwest": {"latitude": sw_lat, "longitude": sw_lon},
            "northeast": {"latitude": ne_lat, "longitude": ne_lon},
            "i_parent_start": i_starts[index],
            "j_parent_start": j_starts[index],
            "e_we": e_we[index],
            "e_sn": e_sn[index],
        })
    return geometries


def _suggest_starts_for_shared_center(
    geogrid: dict[str, Any],
    max_dom: int,
    target_latitude: float,
    target_longitude: float,
) -> tuple[list[int], list[int]]:
    """计算所有嵌套域共享目标中心时的建议起点。"""
    parent_ids = [int(item) for item in _number_list(geogrid.get("parent_id"), max_dom, "parent_id")]
    ratios = [int(item) for item in _number_list(
        geogrid.get("parent_grid_ratio"), max_dom, "parent_grid_ratio"
    )]
    e_we = [int(item) for item in _number_list(geogrid.get("e_we"), max_dom, "e_we")]
    e_sn = [int(item) for item in _number_list(geogrid.get("e_sn"), max_dom, "e_sn")]
    dx = _single_number(geogrid.get("dx"), "dx")
    dy = _single_number(geogrid.get("dy"), "dy")
    ref_lat = _single_number(geogrid.get("ref_lat"), "ref_lat")
    ref_lon = _single_number(geogrid.get("ref_lon"), "ref_lon")
    truelat1 = _single_number(geogrid.get("truelat1"), "truelat1")
    truelat2 = _single_number(geogrid.get("truelat2", truelat1), "truelat2")
    stand_lon = _single_number(geogrid.get("stand_lon", ref_lon), "stand_lon")
    proj = make_lcc_projection(ref_lat, ref_lon, truelat1, truelat2, stand_lon)
    ref_x, ref_y = proj(ref_lon, ref_lat)
    target_x, target_y = proj(target_longitude, target_latitude)

    starts_i = [1] * max_dom
    starts_j = [1] * max_dom
    proposed: list[dict[str, float]] = []
    for index in range(max_dom):
        if index == 0:
            domain_dx, domain_dy = dx, dy
            sw_x = ref_x - (e_we[index] - 1) * dx / 2.0
            sw_y = ref_y - (e_sn[index] - 1) * dy / 2.0
        else:
            parent_index = parent_ids[index] - 1
            parent = proposed[parent_index]
            ratio = ratios[index]
            domain_dx = parent["dx_m"] / ratio
            domain_dy = parent["dy_m"] / ratio
            half_width_parent = (e_we[index] - 1) / (2.0 * ratio)
            half_height_parent = (e_sn[index] - 1) / (2.0 * ratio)
            starts_i[index] = round(
                (target_x - parent["sw_x_m"]) / parent["dx_m"] - half_width_parent
            ) + 1
            starts_j[index] = round(
                (target_y - parent["sw_y_m"]) / parent["dy_m"] - half_height_parent
            ) + 1
            sw_x = parent["sw_x_m"] + (starts_i[index] - 1) * parent["dx_m"]
            sw_y = parent["sw_y_m"] + (starts_j[index] - 1) * parent["dy_m"]
        proposed.append({
            "dx_m": domain_dx,
            "dy_m": domain_dy,
            "sw_x_m": sw_x,
            "sw_y_m": sw_y,
        })
    return starts_i, starts_j


def validate_domain_requirement(
    geogrid: dict[str, Any],
    max_dom: int,
    requirement: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """确定性校验指定 domain 的中心或覆盖范围是否满足案例目标。"""
    normalized = normalize_domain_requirement(requirement, max_dom=max_dom)
    if normalized is None:
        return None
    geometries = calculate_domain_geometries(geogrid, max_dom)
    target = geometries[normalized["target_domain"] - 1]
    target_x, target_y = make_lcc_projection(
        _single_number(geogrid.get("ref_lat"), "ref_lat"),
        _single_number(geogrid.get("ref_lon"), "ref_lon"),
        _single_number(geogrid.get("truelat1"), "truelat1"),
        _single_number(geogrid.get("truelat2", geogrid.get("truelat1")), "truelat2"),
        _single_number(geogrid.get("stand_lon", geogrid.get("ref_lon")), "stand_lon"),
    )(normalized["longitude"], normalized["latitude"])
    geodesic_offset_km = haversine_distance_km(
        normalized["latitude"],
        normalized["longitude"],
        target["center_latitude"],
        target["center_longitude"],
    )
    center_x = (target["sw_x_m"] + target["ne_x_m"]) / 2.0
    center_y = (target["sw_y_m"] + target["ne_y_m"]) / 2.0
    offset_km = sqrt(
        (target_x - center_x) ** 2 + (target_y - center_y) ** 2
    ) / 1000.0
    suggested_i, suggested_j = _suggest_starts_for_shared_center(
        geogrid,
        max_dom,
        normalized["latitude"],
        normalized["longitude"],
    )
    actual_i = [item["i_parent_start"] for item in geometries]
    actual_j = [item["j_parent_start"] for item in geometries]
    optimal_integer_position = actual_i == suggested_i and actual_j == suggested_j
    requested_tolerance_km = normalized.get("tolerance_km")
    default_tolerance_km = 2.0
    discretization_tolerance_km = 0.0
    if normalized["target_domain"] > 1:
        parent = geometries[target["parent_id"] - 1]
        discretization_tolerance_km = (
            sqrt(parent["dx_m"] ** 2 + parent["dy_m"] ** 2) / 2000.0
        )
    tolerance_km = (
        float(requested_tolerance_km)
        if requested_tolerance_km is not None
        else max(
            default_tolerance_km,
            discretization_tolerance_km
            if optimal_integer_position
            else default_tolerance_km,
        )
    )
    tolerance_adjusted = (
        requested_tolerance_km is None
        and optimal_integer_position
        and tolerance_km > default_tolerance_km
        and offset_km > default_tolerance_km
    )
    inside = (
        target["sw_x_m"] <= target_x <= target["ne_x_m"]
        and target["sw_y_m"] <= target_y <= target["ne_y_m"]
    )
    edge_buffer_km = min(
        target_x - target["sw_x_m"],
        target["ne_x_m"] - target_x,
        target_y - target["sw_y_m"],
        target["ne_y_m"] - target_y,
    ) / 1000.0
    min_edge_buffer_km = normalized.get("min_edge_buffer_km", 0.0)
    passed = (
        offset_km <= tolerance_km + 1e-9
        if normalized["mode"] == "center"
        else inside and edge_buffer_km >= min_edge_buffer_km
    )
    return {
        "passed": passed,
        "mode": normalized["mode"],
        "target_domain": f"d{normalized['target_domain']:02d}",
        "target": {
            "latitude": normalized["latitude"],
            "longitude": normalized["longitude"],
        },
        "actual_center": {
            "latitude": target["center_latitude"],
            "longitude": target["center_longitude"],
        },
        "offset_km": offset_km,
        "geodesic_offset_km": geodesic_offset_km,
        "tolerance_km": tolerance_km,
        "requested_tolerance_km": requested_tolerance_km,
        "default_tolerance_km": default_tolerance_km,
        "discretization_tolerance_km": discretization_tolerance_km,
        "tolerance_adjusted": tolerance_adjusted,
        "optimal_integer_position": optimal_integer_position,
        "target_inside_domain": inside,
        "edge_buffer_km": edge_buffer_km,
        "min_edge_buffer_km": min_edge_buffer_km,
        "actual_i_parent_start": actual_i,
        "actual_j_parent_start": actual_j,
        "suggested_i_parent_start": suggested_i,
        "suggested_j_parent_start": suggested_j,
    }


def make_lcc_projection(
    ref_lat: float,
    ref_lon: float,
    truelat1: float,
    truelat2: float,
    stand_lon: float,
) -> Proj:
    """创建与 WRF geogrid 完全兼容的 LCC 投影对象。

    Args:
        ref_lat: 参考纬度（域中心）
        ref_lon: 参考经度（域中心）
        truelat1: 第一标准纬度
        truelat2: 第二标准纬度
        stand_lon: 标准经度（与 y 轴平行）

    Returns:
        pyproj.Proj 对象，可用于正向(lat,lon→x,y)和反向(x,y→lat,lon)转换

    Proj4 字符串:
        +proj=lcc +lat_0={ref_lat} +lon_0={stand_lon}
        +lat_1={truelat1} +lat_2={truelat2}
        +a=6370000 +b=6370000 +no_defs
    """
    proj_str = (
        f"+proj=lcc +lat_0={ref_lat} +lon_0={stand_lon} "
        f"+lat_1={truelat1} +lat_2={truelat2} "
        f"+a={EARTH_RADIUS} +b={EARTH_RADIUS} +no_defs"
    )
    return Proj(proj_str)


def _grid_offsets(
    proj: Proj,
    ref_lat: float,
    ref_lon: float,
    dx: float,
    dy: float,
    e_we: int,
    e_sn: int,
    i_moad_offset: float = 0,
    j_moad_offset: float = 0,
) -> tuple[float, float]:
    """计算网格的 SW 角在投影坐标系中的偏移量。

    WRF 网格：
    - (ref_lat, ref_lon) 位于域中心
    - 网格范围（unstaggered）：(e_we-1)*dx 宽，(e_sn-1)*dy 高
    - SW 角（i=0, j=0）在中心坐标减去半个网格范围
    - 嵌套域需要加上在 MOAD 坐标系中的累积偏移

    Args:
        proj: LCC 投影对象
        ref_lat, ref_lon: 参考点经纬度（域中心）
        dx, dy: 网格分辨率 (m)
        e_we, e_sn: 网格点数
        i_moad_offset: 嵌套域在 MOAD 坐标系中的 i 偏移（父网格单位）
        j_moad_offset: 嵌套域在 MOAD 坐标系中的 j 偏移（父网格单位）

    Returns:
        (offset_x, offset_y) — SW 角在投影坐标系中的坐标 (m)
    """
    cx, cy = proj(ref_lon, ref_lat)  # 注意 proj 的接口是 (lon, lat)
    half_w = (e_we - 1) * dx * 0.5
    half_h = (e_sn - 1) * dy * 0.5
    offset_x = cx - half_w + i_moad_offset * dx
    offset_y = cy - half_h + j_moad_offset * dy
    return offset_x, offset_y


def latlon_to_grid_ij(
    proj: Proj,
    ref_lat: float,
    ref_lon: float,
    dx: float,
    dy: float,
    e_we: int,
    e_sn: int,
    target_lat: float,
    target_lon: float,
    i_moad_offset: float = 0,
    j_moad_offset: float = 0,
) -> tuple[float, float]:
    """将经纬度转换为 WRF 网格坐标 (i, j)。

    (0, 0) = SW 角，(e_we-1, e_sn-1) = NE 角。

    Args:
        proj: LCC 投影对象
        ref_lat, ref_lon: 参考点（域中心）
        dx, dy: 网格分辨率 (m)
        e_we, e_sn: 网格点数
        target_lat, target_lon: 目标经纬度
        i_moad_offset, j_moad_offset: 嵌套域在 MOAD 中偏移

    Returns:
        (i, j) 浮点网格坐标
    """
    offset_x, offset_y = _grid_offsets(
        proj, ref_lat, ref_lon, dx, dy, e_we, e_sn,
        i_moad_offset, j_moad_offset,
    )
    tx, ty = proj(target_lon, target_lat)
    i = (tx - offset_x) / dx
    j = (ty - offset_y) / dy
    return i, j


def _compute_moad_offsets(
    max_dom: int,
    dx_parent: float,
    dy_parent: float,
    parent_grid_ratios: list[int],
    i_parent_starts: list[int],
    j_parent_starts: list[int],
) -> tuple[list[float], list[float]]:
    """计算每个域相对于 MOAD（最外层）的累积偏移。

    每个嵌套域的 SW 角在 MOAD 坐标系中的位置 =
        父域的 SW 角 + (i_parent_start - 1) * 累积比例

    Args:
        max_dom: 总域数
        dx_parent: 最外层分辨率 (m)
        dy_parent: 最外层分辨率 (m)
        parent_grid_ratios: 各域父网格比例 [1, r1, r2, ...]
        i_parent_starts: 各域在父域中起始 i
        j_parent_starts: 各域在父域中起始 j

    Returns:
        (i_offsets, j_offsets) — 每域 SW 角在 MOAD 坐标系中的网格偏移
    """
    i_offsets = [0.0] * max_dom
    j_offsets = [0.0] * max_dom

    for d in range(1, max_dom):
        cum_ratio = 1
        # 从 d 域向上追溯到 MOAD
        for ancestor in range(d - 1, -1, -1):
            cum_ratio *= parent_grid_ratios[ancestor + 1]
        ratio = parent_grid_ratios[d]
        i_offsets[d] = i_offsets[d - 1] + (i_parent_starts[d] - 1) * cum_ratio / ratio
        j_offsets[d] = j_offsets[d - 1] + (j_parent_starts[d] - 1) * cum_ratio / ratio

    # 修复：更直接的累积方式
    i_offsets = [0.0] * max_dom
    j_offsets = [0.0] * max_dom
    for d in range(1, max_dom):
        # d 在父域的坐标中偏移
        i_offsets[d] = (i_parent_starts[d] - 1)
        j_offsets[d] = (j_parent_starts[d] - 1)
        # 加上父域自身的偏移（换算到 d 的分辨率）
        prev_ratio = parent_grid_ratios[d]
        i_offsets[d] += i_offsets[d - 1] * prev_ratio
        j_offsets[d] += j_offsets[d - 1] * prev_ratio

    return i_offsets, j_offsets


def compute_nest_position(
    parent_dx: float,
    parent_dy: float,
    parent_e_we: int,
    parent_e_sn: int,
    ref_lat: float,
    ref_lon: float,
    truelat1: float,
    truelat2: float,
    stand_lon: float,
    center_lat: float,
    center_lon: float,
    ratio: int,
    nest_e_we: int,
    nest_e_sn: int,
) -> tuple[int, int]:
    """计算嵌套域在其父域中的起始位置 (i_parent_start, j_parent_start)。

    算法（参考 WRFDomainWizard geogrid.js）：
    1. 创建父域的 LCC 投影
    2. 计算父域原点偏移
    3. 将嵌套中心经纬度转成父域网格坐标
    4. 从中心反推下边界 i_parent_start/j_parent_start
    5. 校验边界，确保不超出父域

    Args:
        parent_dx, parent_dy: 父域分辨率 (m)
        parent_e_we, parent_e_sn: 父域网格点数
        ref_lat, ref_lon: 投影参考点（通常为父域中心）
        truelat1, truelat2: LCC 标准纬度
        stand_lon: 标准经度
        center_lat, center_lon: 嵌套域中心经纬度
        ratio: parent_grid_ratio
        nest_e_we, nest_e_sn: 嵌套域网格点数

    Returns:
        (i_parent_start, j_parent_start) — WRF 1-based 起始坐标
    """
    proj = make_lcc_projection(ref_lat, ref_lon, truelat1, truelat2, stand_lon)

    # 嵌套域的半宽在半父网格中的网格数
    half_i = (nest_e_we - 1) / (2.0 * ratio)
    half_j = (nest_e_sn - 1) / (2.0 * ratio)

    # 中心在父域网格坐标中（0-based）
    i_center, j_center = latlon_to_grid_ij(
        proj, ref_lat, ref_lon,
        parent_dx, parent_dy,
        parent_e_we, parent_e_sn,
        center_lat, center_lon,
    )

    # 下边界（WRF 1-based）
    i_start = round(i_center - half_i) + 1
    j_start = round(j_center - half_j) + 1

    # 校验并调整：不能超出父域边界
    # 嵌套域上边界在父域网格中的位置
    i_end = i_start + (nest_e_we - 1) / ratio
    j_end = j_start + (nest_e_sn - 1) / ratio

    # 最小值 1
    i_start = max(1, i_start)
    j_start = max(1, j_start)

    # 确保不超出父域东/北边界
    max_i_start = parent_e_we - (nest_e_we - 1) / ratio
    max_j_start = parent_e_sn - (nest_e_sn - 1) / ratio
    if i_start > max_i_start:
        i_start = int(max_i_start)
    if j_start > max_j_start:
        j_start = int(max_j_start)

    return int(i_start), int(j_start)


def compute_all_nest_positions(
    max_dom: int,
    dx_list: list[float],
    dy_list: list[float],
    e_we_list: list[int],
    e_sn_list: list[int],
    ratio_list: list[int],
    ref_lat: float,
    ref_lon: float,
    truelat1: float,
    truelat2: float,
    stand_lon: float,
    center_lat: float,
    center_lon: float,
) -> tuple[list[int], list[int]]:
    """为多层嵌套一次性计算所有 i_parent_start/j_parent_start。

    所有嵌套域共享同一个中心经纬度（标准的多层嵌套配置）。

    Args:
        max_dom: 总域数
        dx_list, dy_list: 各域分辨率 [d01, d02, ...]
        e_we_list, e_sn_list: 各域网格点数
        ratio_list: 各域相对于父域的比例 [1, r2, r3, ...]
        ref_lat, ref_lon: 投影参考点
        truelat1, truelat2: LCC 标准纬度
        stand_lon: 标准经度
        center_lat, center_lon: 所有嵌套域的中心经纬度

    Returns:
        (i_parent_starts, j_parent_starts) — 1-based 起始坐标列表
    """
    i_starts = [1] * max_dom
    j_starts = [1] * max_dom

    for d in range(1, max_dom):
        i_s, j_s = compute_nest_position(
            parent_dx=dx_list[d - 1],
            parent_dy=dy_list[d - 1],
            parent_e_we=e_we_list[d - 1],
            parent_e_sn=e_sn_list[d - 1],
            ref_lat=ref_lat,
            ref_lon=ref_lon,
            truelat1=truelat1,
            truelat2=truelat2,
            stand_lon=stand_lon,
            center_lat=center_lat,
            center_lon=center_lon,
            ratio=ratio_list[d],
            nest_e_we=e_we_list[d],
            nest_e_sn=e_sn_list[d],
        )
        i_starts[d] = i_s
        j_starts[d] = j_s

    return i_starts, j_starts


def adjust_nest_geometry(
    parent_e_we: int,
    parent_e_sn: int,
    i_parent_start: int,
    j_parent_start: int,
    ratio: int,
    e_we: int,
    e_sn: int,
) -> tuple[int, int, list[str]]:
    """验证并调整嵌套域尺寸，确保不超出父域边界。

    Returns:
        (adjusted_e_we, adjusted_e_sn, warnings)
    """
    warnings: list[str] = []
    adj_ew = e_we
    adj_es = e_sn

    i_end = i_parent_start + (adj_ew - 1) / ratio
    j_end = j_parent_start + (adj_es - 1) / ratio

    if i_end > parent_e_we:
        max_ew = int((parent_e_we - i_parent_start) * ratio + 1)
        max_ew_aligned = max_ew - ((max_ew - 1) % ratio)
        warnings.append(
            f"嵌套超出东边界，e_we {adj_ew} → {max_ew_aligned} "
            f"（i_start={i_parent_start}, parent_e_we={parent_e_we}）"
        )
        adj_ew = max_ew_aligned

    if j_end > parent_e_sn:
        max_es = int((parent_e_sn - j_parent_start) * ratio + 1)
        max_es_aligned = max_es - ((max_es - 1) % ratio)
        warnings.append(
            f"嵌套超出北边界，e_sn {adj_es} → {max_es_aligned} "
            f"（j_start={j_parent_start}, parent_e_sn={parent_e_sn}）"
        )
        adj_es = max_es_aligned

    if (adj_ew - 1) % ratio != 0:
        adj_ew -= (adj_ew - 1) % ratio
    if (adj_es - 1) % ratio != 0:
        adj_es -= (adj_es - 1) % ratio

    return adj_ew, adj_es, warnings
