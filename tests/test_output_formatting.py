"""终端工具结果格式化测试。"""

from agent.output import _fmt_extract_metrics


# 验证 PSFC 原始 Pa 数值会换算为 hPa 后显示。
def test_extract_metrics_formats_surface_pressure_as_hpa():
    details, error = _fmt_extract_metrics({
        "domains": {
            "d01": {
                "dimensions": {"west_east": 10, "south_north": 10},
                "surface": {"PSFC": {"min": 53241.8, "max": 101020.55}},
            }
        }
    })

    assert error == ""
    assert "  气压：532.42 ~ 1010.21 hPa" in details
