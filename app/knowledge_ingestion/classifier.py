"""内容分类器 — 根据文本内容推断知识类别。

规则分类器（快速、无依赖）+ AI 辅助（可选）。
"""

from __future__ import annotations

import re
from pathlib import Path

# 类别关键词映射
_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "namelist": [
        "namelist", "参数", "dx", "dy", "e_we", "e_sn", "max_dom", "parent_grid",
        "time_step", "io_form", "history_interval", "frames_per_outfile",
        "mp_physics", "cu_physics", "ra_lw_physics", "bl_pbl_physics",
        "sf_surface_physics", "sf_urban_physics", "p_top_requested",
        "num_metgrid_levels", "e_vert", "dzbot", "fdda", "obs_nudge",
        "grid_fdda", "spectral nudging", "relaxation", "nudging",
    ],
    "physics": [
        "物理方案", "微物理", "边界层", "陆面", "积云", "辐射",
        "长波辐射", "短波辐射", "mp_physics", "bl_pbl", "cu_physics",
        "sf_surface", "ra_lw", "ra_sw", "微物理过程", "云微物理",
        "yonsei university", "mellor-yamada", "thompson", "morrison",
        "wsm6", "lin scheme", "noah lsm", "urban canopy",
    ],
    "palm": [
        "palm", "大涡模拟", "les", "palm model", "palm input", "palm output",
        "palm_dx", "palm_dy", "palm_nz", "palm_dz", "palmpy",
        "d3q", "prandtl layer", "constant flux layer",
        "建筑物", "urban surface", "canopy flow", "roughness length",
    ],
    "troubleshooting": [
        "错误", "报错", "失败", "崩溃", "异常", "error", "failed",
        "cfl", "nan", "浮点", "mpi", "segmentation fault",
        "rsl.error", "wrfout", "核心转储", "killed", "oom",
        "磁盘空间", "disk quota", "permission denied",
    ],
    "constraints": [
        "约束", "限制", "不能", "必须", "禁止", "兼容",
        "不能同时", "不支持", "冲突", "只能",
        "parent_grid_ratio", "整数倍", "嵌套比例",
        "cfl 条件", "时间步长", "稳定性", "数值稳定",
    ],
    "data": [
        "数据", "下载", "gfs", "era5", "fnl", "gfs", "cfsr",
        "再分析", "reanalysis", "forecast", "grib", "vtable",
        "ungrib", "metgrid", "geogrid", "排放", "emission",
        "landuse", "land cover", "土壤", "地形", "topography",
    ],
    "experience": [
        "经验", "心得", "教训", "踩坑", "笔记", "note",
        "解决方案", "解决", "修复", "临时", "workaround",
        "hack", "trick", "tip", "最佳实践",
    ],
}

# 文件名到类别的映射（当标题或文件名包含关键词时）
_FILENAME_CATEGORY_MAP: dict[str, str] = {
    "namelist": "namelist",
    "参数": "namelist",
    "physics": "physics",
    "物理": "physics",
    "palm": "palm",
    "error": "troubleshooting",
    "错误": "troubleshooting",
    "故障": "troubleshooting",
    "约束": "constraints",
    "constraint": "constraints",
    "数据": "data",
    "vtable": "data",
    "经验": "experience",
    "踩坑": "experience",
}


def classify_content(
    content: str,
    title: str = "",
    filename: str = "",
) -> str:
    """对内容进行分类，返回最匹配的知识类别。

    Returns:
        类别名称: namelist / physics / palm / troubleshooting /
                  constraints / data / experience / uncategorized
    """
    # 1. 文件名匹配
    fname_lower = Path(filename).stem.lower() if filename else ""
    for keyword, cat in _FILENAME_CATEGORY_MAP.items():
        if keyword in fname_lower:
            return cat

    # 2. 标题匹配
    title_lower = title.lower()
    for keyword, cat in _FILENAME_CATEGORY_MAP.items():
        if keyword in title_lower:
            return cat

    # 3. 内容关键词评分
    text_lower = content.lower()
    scores: dict[str, int] = {}
    for category, keywords in _CATEGORY_KEYWORDS.items():
        score = 0
        for kw in keywords:
            # 每出现一次关键词 +1，长关键词加权
            count = text_lower.count(kw.lower())
            if count > 0:
                weight = 3 if len(kw) > 15 else (2 if len(kw) > 8 else 1)
                score += count * weight
        if score > 0:
            scores[category] = score

    if not scores:
        return "uncategorized"

    # 返回最高分
    best = max(scores, key=scores.get)
    return best


def suggest_tags(content: str, title: str = "") -> list[str]:
    """从内容中提取关键词标签（最多 5 个）。"""
    # 基础标签集
    all_tags: list[str] = []

    # 从已知关键词中匹配
    text_lower = (title + " " + content[:3000]).lower()

    # 检查 WRF / PALM 体系
    if "wrf" in text_lower or "wps" in text_lower or "real.exe" in text_lower:
        all_tags.append("WRF")
    if "palm" in text_lower and "wrf4palm" not in text_lower:
        all_tags.append("PALM")
    if "fdda" in text_lower:
        all_tags.append("FDDA")
    if "雷达" in text_lower or "radar" in text_lower:
        all_tags.append("雷达")

    # 常见缩写
    abbrev_patterns = [
        (r"\bmpi\b", "MPI"),
        (r"\bcfl\b", "CFL"),
        (r"\bgfs\b", "GFS"),
        (r"\bera5\b", "ERA5"),
        (r"\bnam\b", "NAM"),
        (r"\bgcm\b", "GCM"),
        (r"\brcm\b", "RCM"),
        (r"\b(?:obs|obsgrid)\b", "OBSGRID"),
    ]
    for pat, tag in abbrev_patterns:
        if re.search(pat, text_lower):
            if tag not in all_tags:
                all_tags.append(tag)

    return all_tags[:5]
