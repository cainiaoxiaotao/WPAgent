"""validate_namelist — 程序化校验 namelist 配置的硬性约束。

校验项：
1. (e_we-1)%%ratio==0, (e_sn-1)%%ratio==0 — 网格对齐
2. 嵌套域不超出父域 — 边界检查
3. time_step <= 6×dx — CFL 稳定
4. PBL-SFCLAY 配对 — 物理一致性
5. cu_physics=0 when dx<5km — 积云参数化适用范围
6. parent_grid_ratio 为奇数 — 网格交错要求
"""

from __future__ import annotations


# PBL → SFCLAY 强制配对表
PBL_SFCLAY_PAIRS: dict[int, list[int]] = {
    1: [1, 91],       # YSU
    2: [2],           # MYJ
    3: [3],           # GFS (NMM)
    4: [4],           # QNSE-EDMF
    5: [1, 2, 5, 91],  # MYNN2
    6: [1, 2, 5, 91],  # MYNN3
    7: [1, 7, 91],    # ACM2
    8: [1, 2, 91],    # BouLac
    9: [1, 2, 91],    # UW
    10: [10],         # TEMF
    11: [1, 91],      # Shin-Hong
    12: [1, 91],      # GBM
    99: [1, 91],      # MRF
}


def validate_namelist_config(namelist: dict) -> dict:
    """校验 namelist 配置的所有硬性约束。

    Args:
        namelist: WRF namelist 参数字典，格式:
            {
                "max_dom": 4,
                "dx": [27000, 9000, 3000, 1000],
                "dy": [27000, 9000, 3000, 1000],
                "e_we": [100, 100, 100, 100],
                "e_sn": [100, 100, 100, 100],
                "parent_grid_ratio": [1, 3, 3, 3],
                "i_parent_start": [1, 34, 34, 45],
                "j_parent_start": [1, 34, 34, 45],
                "time_step": 150,
                "bl_pbl_physics": [2, 2, 2, 2],
                "sf_sfclay_physics": [2, 2, 2, 2],
                "cu_physics": [1, 1, 0, 0],
                "dx": [27000, 9000, 3000, 1000],
                "sf_urban_physics": [0, 0, 0, 0],
                "feedback": 1,
            }

    Returns:
        {"valid": bool, "errors": [str], "warnings": [str]}
    """
    errors: list[str] = []
    warnings: list[str] = []

    max_dom = namelist.get("max_dom", 1)
    if not isinstance(max_dom, int):
        max_dom = _safe_int(max_dom, 1)
    max_dom = max(1, max_dom)

    ratios = _list_param(namelist, "parent_grid_ratio", max_dom)
    dx_list = _list_param(namelist, "dx", max_dom)
    dy_list = _list_param(namelist, "dy", max_dom)
    e_we_list = _list_param(namelist, "e_we", max_dom)
    e_sn_list = _list_param(namelist, "e_sn", max_dom)
    i_start = _list_param(namelist, "i_parent_start", max_dom)
    j_start = _list_param(namelist, "j_parent_start", max_dom)

    # ── 1. parent_grid_ratio 必须为奇数（d01 的 ratio=1 是 1 也算奇数）──
    for d in range(max_dom):
        r = int(ratios[d]) if d < len(ratios) else 3
        if r % 2 == 0:
            errors.append(f"d0{d+1}: parent_grid_ratio={r} 为偶数，real-data ARW 必须使用奇数比值")

    # ── 2. (e_we-1)%ratio==0, (e_sn-1)%ratio==0 ──
    for d in range(max_dom):
        r = int(ratios[d]) if d < len(ratios) else 3
        ew = int(e_we_list[d]) if d < len(e_we_list) else 100
        es = int(e_sn_list[d]) if d < len(e_sn_list) else 100
        if (ew - 1) % r != 0:
            errors.append(f"d0{d+1}: (e_we-1)%ratio = {(ew-1)}%{r} = {(ew-1)%r} != 0，违反嵌套对齐规则")
        if (es - 1) % r != 0:
            errors.append(f"d0{d+1}: (e_sn-1)%ratio = {(es-1)}%{r} = {(es-1)%r} != 0，违反嵌套对齐规则")

    # ── 3. 嵌套域不超出父域边界 ──
    for d in range(1, max_dom):
        r = int(ratios[d]) if d < len(ratios) else 3
        is_p = int(i_start[d]) if d < len(i_start) else 1
        js_p = int(j_start[d]) if d < len(j_start) else 1
        ew = int(e_we_list[d]) if d < len(e_we_list) else 100
        es = int(e_sn_list[d]) if d < len(e_sn_list) else 100
        p_ew = int(e_we_list[d - 1]) if d - 1 < len(e_we_list) else 100
        p_es = int(e_sn_list[d - 1]) if d - 1 < len(e_sn_list) else 100

        if is_p + (ew - 1) // r > p_ew:
            end = is_p + (ew - 1) // r
            errors.append(f"d0{d+1}: 嵌套超出父域东边界（i_end={end} > parent_e_we={p_ew}）")
        if js_p + (es - 1) // r > p_es:
            end = js_p + (es - 1) // r
            errors.append(f"d0{d+1}: 嵌套超出父域北边界（j_end={end} > parent_e_sn={p_es}）")

    # ── 4. 嵌套域离父域边界至少 4 个父网格（推荐） ──
    for d in range(1, max_dom):
        r = int(ratios[d]) if d < len(ratios) else 3
        is_p = int(i_start[d]) if d < len(i_start) else 1
        js_p = int(j_start[d]) if d < len(j_start) else 1
        ew = int(e_we_list[d]) if d < len(e_we_list) else 100
        es = int(e_sn_list[d]) if d < len(e_sn_list) else 100
        p_ew = int(e_we_list[d - 1]) if d - 1 < len(e_we_list) else 100
        p_es = int(e_sn_list[d - 1]) if d - 1 < len(e_sn_list) else 100

        if is_p < 5:
            warnings.append(f"d0{d+1}: i_parent_start={is_p}<5，嵌套域离父域西边界太近（推荐≥4个父网格）")
        if js_p < 5:
            warnings.append(f"d0{d+1}: j_parent_start={js_p}<5，嵌套域离父域南边界太近（推荐≥4个父网格）")
        if is_p + (ew - 1) // r > p_ew - 4:
            warnings.append(f"d0{d+1}: 嵌套域离父域东边界太近")
        if js_p + (es - 1) // r > p_es - 4:
            warnings.append(f"d0{d+1}: 嵌套域离父域北边界太近")

    # ── 5. time_step 稳定性检查 ──
    ts = _safe_int(namelist.get("time_step", 60))
    dx0 = _safe_int(dx_list[0]) if dx_list else 27000
    dx0_km = dx0 / 1000
    if ts > 6 * dx0_km:
        errors.append(f"time_step={ts}s 超过 d01 稳定性上限 {6*dx0_km:.0f}s（6×{dx0_km:.0f}km）")
    elif ts > 4 * dx0_km:
        warnings.append(f"time_step={ts}s 偏大，d01 推荐值 ≤{4*dx0_km:.0f}s（复杂地形建议）")

    # ── 6. PBL-SFCLAY 配对检查 ──
    pbl_list = _list_param(namelist, "bl_pbl_physics", max_dom)
    sfc_list = _list_param(namelist, "sf_sfclay_physics", max_dom)
    for d in range(max_dom):
        pbl = int(pbl_list[d]) if d < len(pbl_list) else 0
        sfc = int(sfc_list[d]) if d < len(sfc_list) else 1
        if pbl > 0 and pbl in PBL_SFCLAY_PAIRS:
            if sfc not in PBL_SFCLAY_PAIRS[pbl]:
                errors.append(
                    f"d0{d+1}: bl_pbl_physics={pbl} 与 sf_sfclay_physics={sfc} 不配对"
                    f"（需为 {PBL_SFCLAY_PAIRS[pbl]}）"
                )

    # ── 7. 积云参数化适用范围（cu_physics=0 when dx<5km）──
    cu_list = _list_param(namelist, "cu_physics", max_dom)
    for d in range(max_dom):
        cu = int(cu_list[d]) if d < len(cu_list) else 0
        dx_d = int(dx_list[d]) if d < len(dx_list) else 27000
        if cu != 0 and dx_d < 5000:
            warnings.append(f"d0{d+1}: cu_physics={cu} 但 dx={dx_d}m<5km，建议 cu_physics=0（显式解析对流）")

    # ── 8. sf_urban_physics 需要 Noah LSM ──
    urban_list = _list_param(namelist, "sf_urban_physics", max_dom)
    sfc_list = _list_param(namelist, "sf_surface_physics", max_dom)
    for d in range(max_dom):
        urban = int(urban_list[d]) if d < len(urban_list) else 0
        sfc_surf = int(sfc_list[d]) if d < len(sfc_list) else 2
        if urban > 0 and sfc_surf != 2:
            errors.append(f"d0{d+1}: sf_urban_physics={urban} 要求 sf_surface_physics=2 (Noah LSM)，当前={sfc_surf}")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "error_count": len(errors),
        "warning_count": len(warnings),
    }


def _safe_int(v, default=0):
    """安全地将值转为 int，失败时返回默认值。"""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, str):
        v = v.strip()
        if v:
            try:
                return int(float(v))
            except (ValueError, TypeError):
                pass
    return default


def _list_param(namelist: dict, key: str, max_dom: int) -> list:
    """获取 namelist 参数，确保返回长度为 max_dom 的列表。

    支持 int, float, list, 以及逗号分隔字符串（如 "1, 3, 3, 3"）。
    """
    val = namelist.get(key, [])
    if isinstance(val, (int, float)):
        return [_safe_int(val)] * max_dom
    if isinstance(val, str):
        # 处理逗号分隔字符串: "1, 3, 3, 3" → [1, 3, 3, 3]
        parts = [p.strip() for p in val.split(",") if p.strip()]
        result = [_safe_int(p) for p in parts]
        while len(result) < max_dom:
            result.append(result[-1] if result else 0)
        return result[:max_dom]
    if isinstance(val, (list, tuple)):
        result = [_safe_int(v) for v in val]
        while len(result) < max_dom:
            result.append(result[-1] if result else 0)
        return result[:max_dom]
    return [0] * max_dom
